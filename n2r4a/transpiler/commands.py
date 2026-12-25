"""Command-level helpers for flow compilation.

These helpers intentionally deal with *control flow* (conditions, assignments,
goto targets, choices) rather than asset/visual mapping.  Content renderers can
reuse the same event model and add their own handlers later.
"""
from __future__ import annotations

import logging
import re
from typing import Any

_LOG = logging.getLogger(__name__)

CONTROL_CONTROL = {"true", "false", "True", "False", "none", "None"}
_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')


def _protect_literals(s: str) -> tuple[str, list[str]]:
    lits: list[str] = []

    def repl(m: re.Match) -> str:
        lits.append(m.group(0))
        return f"__PKK_LIT_{len(lits) - 1}__"

    return _LITERAL_RE.sub(repl, s), lits


def _restore_literals(s: str, lits: list[str]) -> str:
    for i, lit in enumerate(lits):
        s = s.replace(f"__PKK_LIT_{i}__", lit)
    return s


def cond_to_python(cond: str) -> str:
    """Convert Naninovel conditions / choice guards to a Ren'Py expression."""
    s = (cond or "").strip().strip("\r\n\t ")
    if not s:
        return "True"
    # Drop an unbalanced trailing quote so malformed conditions stay parseable.
    for q in ('"', "'"):
        if s.endswith(q) and s.count(q) % 2 == 1:
            _LOG.warning("Dropped unbalanced trailing quote %r in condition: %r", q, cond)
            s = s[:-1].strip()
            break
    s, lits = _protect_literals(s)
    s = s.replace("&&", " and ").replace("||", " or ")
    # "!" is logical not, but never touch "!=".
    s = re.sub(r"(?<![=!<>])!(?!=)", " not ", s)
    # Naninovel writes flag checks as X=true / X=false. Support Unicode identifiers.
    s = re.sub(r"([^\W\d]\w*)\s*=\s*true\b", r"\1", s)
    s = re.sub(r"([^\W\d]\w*)\s*=\s*false\b", r"not \1", s)
    # Remaining single "=" are comparisons (e.g. g_Counter=2).
    s = re.sub(r"(?<![=!<>])=(?!=)", "==", s)
    s = re.sub(r"\s+", " ", s).strip()
    return _restore_literals(s, lits)


def split_semicolons(expr: str) -> list[str]:
    """Split assignments on semicolons that are outside quoted strings."""
    out: list[str] = []
    cur: list[str] = []
    quote: str | None = None
    escape = False
    for ch in expr:
        if escape:
            cur.append(ch)
            escape = False
            continue
        if ch == "\\" and quote:
            cur.append(ch)
            escape = True
            continue
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            cur.append(ch)
            continue
        if ch == ";":
            out.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    if cur:
        out.append("".join(cur).strip())
    return [x for x in out if x]


def _rhs_to_python(rhs: str) -> str:
    rhs = rhs.strip()
    if rhs == "true":
        return "True"
    if rhs == "false":
        return "False"
    if re.fullmatch(r"-?\d+", rhs):
        return rhs
    if re.fullmatch(r"-?\d+\.\d+", rhs):
        return rhs
    if (rhs.startswith('"') and rhs.endswith('"')) or (rhs.startswith("'") and rhs.endswith("'")):
        return rhs
    # Unity's Random.Range(a,b) -> Ren'Py's random helper.
    rhs = re.sub(r"\brandom\s*\(", "renpy.random.uniform(", rhs)
    return rhs


def assignment_to_python(expr: str) -> list[str]:
    """Return one or more Ren'Py python statements for a Naninovel set RHS.

    Supports X=..., X+=..., X-=..., X++, X--, !X (set false), and semicolon
    separated lists.
    """
    stmts: list[str] = []
    for part in split_semicolons(expr):
        p = part.strip()
        if not p:
            continue
        if p.startswith("!") and "=" not in p:
            name = p[1:].strip()
            if name:
                stmts.append(f"$ {name} = False")
            continue
        # Naninovel's init-if-unset assignment (e.g. g_Flag?=false).
        m = re.match(r"^([^\W\d]\w*)\s*\?=\s*(.+)$", p, re.S)
        if m:
            stmts.append(f"if not {m.group(1)}:")
            stmts.append(f"    $ {m.group(1)} = {_rhs_to_python(m.group(2))}")
            continue
        if p.endswith("++"):
            name = p[:-2].strip()
            stmts.append(f"$ {name} += 1")
            continue
        if p.endswith("--"):
            name = p[:-2].strip()
            stmts.append(f"$ {name} -= 1")
            continue
        # Support Unicode custom variable identifiers.
        m = re.match(r"^([^\W\d]\w*)\s*(\+=|-=|\*=|/=)\s*(.+)$", p, re.S)
        if m:
            stmts.append(f"$ {m.group(1)} {m.group(2)} {_rhs_to_python(m.group(3))}")
            continue
        m = re.match(r"^([^\W\d]\w*)\s*=\s*(.+)$", p, re.S)
        if m:
            stmts.append(f"$ {m.group(1)} = {_rhs_to_python(m.group(2))}")
            continue
        # Unknown assignment; keep it visible rather than silently dropping it.
        stmts.append(f"# TODO set: {p}")
    return stmts


def _choice_button_index(fields: list[str]) -> int | None:
    for i, x in enumerate(fields):
        if x.startswith("CustomerButtons/"):
            return i
    # Be tolerant of a renamed button asset: the handler follows the button.
    for i, x in enumerate(fields):
        if "Button" in x and i + 1 < len(fields) and "ChoiceHandler" in fields[i + 1]:
            return i
    return None


def _is_set_field(x: str) -> bool:
    x = x.strip()
    if not x:
        return False
    if "=" in x or ";" in x or "++" in x or "--" in x:
        return True
    # A bare "!flag" in the tail is a flag clear.
    return x.startswith("!") and not re.search(r"[\s/]", x)


def _looks_like_target(x: str) -> bool:
    x = x.strip()
    if not x or _is_set_field(x):
        return False
    return not x.replace("\r", "").replace("\n", "").replace("\t", "").strip() == ""


def parse_choice(event) -> dict[str, Any]:
    """Extract structured choice data from an AddChoice event.

    Uses exact typed ``event.params`` when parsed via TypeTree, and falls back
    to the legacy ``post_fields`` heuristic for raw-string-pool events.
    """
    params = getattr(event, "params", None) or {}
    if params and ("ChoiceSummary" in params or "ButtonPath" in params or "GotoPath" in params):
        cond_val = params.get("ConditionalExpression")
        cond_str = cond_val.strip() if isinstance(cond_val, str) else ""
        summary = params.get("ChoiceSummary")
        if isinstance(summary, dict) and "expr" in summary:
            text = str(summary["expr"])
        else:
            text = str(summary or "")
        goto_raw = params.get("GotoPath")
        target = None
        if isinstance(goto_raw, dict) and ("name" in goto_raw or "value" in goto_raw):
            name = (goto_raw.get("name") or "").strip() if isinstance(goto_raw.get("name"), str) else ""
            val = (goto_raw.get("value") or "").strip() if isinstance(goto_raw.get("value"), str) else ""
            if name and val:
                target = f"{name}.{val}"
            elif name:
                target = f"{name}."
            elif val:
                target = val
        elif isinstance(goto_raw, str) and goto_raw.strip():
            target = goto_raw.strip()
        set_expr = params.get("SetExpression")
        sets = assignment_to_python(set_expr) if isinstance(set_expr, str) and set_expr.strip() else []
        return {
            "condition": cond_str,
            "text": text,
            "button": str(params.get("ButtonPath") or ""),
            "handler": str(params.get("HandlerId") or ""),
            "target": target,
            "sets": sets,
            "tail": [],
            "error": "",
        }
    post = list(event.post_fields)
    bidx = _choice_button_index(post)
    info: dict[str, Any] = {
        "condition": event.pre_fields[0].strip() if event.pre_fields else "",
        "text": "",
        "button": "",
        "handler": "",
        "target": None,
        "sets": [],
        "tail": [],
        "error": "",
    }
    if bidx is None:
        info["error"] = "no CustomerButtons/ button field"
        return info
    pre = post[:bidx]
    info["text"] = max(pre, key=lambda x: len(x.strip())) if pre else ""
    info["button"] = post[bidx]
    info["handler"] = post[bidx + 1] if bidx + 1 < len(post) else ""
    tail = post[bidx + 2:]
    info["tail"] = tail
    target = None
    for x in tail:
        if _is_set_field(x):
            info["sets"].extend(assignment_to_python(x))
        elif target is None and _looks_like_target(x):
            target = x.strip()
        elif x.strip():
            # A second non-set target is unexpected; keep it in the report.
            info.setdefault("extra_tail", []).append(x)
    info["target"] = target
    return info


def parse_set(event) -> dict[str, Any]:
    """SetCustomVariable supports an optional pre-script-id condition."""
    params = getattr(event, "params", None) or {}
    if params and "Expression" in params:
        cond_val = params.get("ConditionalExpression")
        condition = cond_val.strip() if isinstance(cond_val, str) else ""
        expr = params.get("Expression")
        raw = [expr] if isinstance(expr, str) else []
        stmts = assignment_to_python(expr) if isinstance(expr, str) else []
        return {"condition": condition, "stmts": stmts, "raw": raw}
    condition = event.pre_fields[0].strip() if event.pre_fields else ""
    stmts: list[str] = []
    for f in event.post_fields:
        stmts.extend(assignment_to_python(f))
    return {"condition": condition, "stmts": stmts, "raw": list(event.post_fields)}


def parse_goto(event) -> list[str]:
    """Return the target fields of a Goto command.

    One field: label, Script.Label, or Script.  Two fields: script + label
    (the second may be a whitespace placeholder such as "\\r" for "script
    entry").
    """
    params = getattr(event, "params", None) or {}
    if params and "Path" in params:
        p = params["Path"]
        if isinstance(p, dict) and ("name" in p or "value" in p):
            out = []
            if p.get("name"):
                out.append(str(p["name"]).strip())
            if p.get("value"):
                out.append(str(p["value"]).strip())
            return out
        if isinstance(p, str):
            return [p.strip()]
    return [x.strip() for x in event.fields if x is not None]


def parse_if(event) -> str:
    params = getattr(event, "params", None) or {}
    if params and "Expression" in params and isinstance(params["Expression"], str):
        return params["Expression"]
    return event.fields[0] if event.fields else ""


def _plain_text(text: str) -> str:
    s = text
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    # Naninovel {g_X} placeholders become Ren'Py [g_X] interpolation.
    s = re.sub(r"\{([^\W\d]\w*)\}", r"[\1]", s)
    s = re.sub(r"\{[^}]*\}", "", s)
    return s.strip()


def _renpy_string(text: str) -> str:
    s = _plain_text(text)
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    s = s.replace("\r", "").replace("\n", "\\n")
    return s


def choice_text_to_renpy(text: str) -> str:
    return _renpy_string(text)


def display_text(text: str) -> str:
    return _plain_text(text)


def collect_identifiers(text: str) -> set[str]:
    """Collect variable-like identifiers from a condition/assignment string."""
    if not text:
        return set()
    s, _ = _protect_literals(text)
    return set(re.findall(r"[^\W\d]\w*", s)) - {
        "and", "or", "not", "true", "false", "True", "False", "None",
        "in", "is", "if", "else",
    }

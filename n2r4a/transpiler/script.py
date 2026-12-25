"""Parse Naninovel script bundles into a complete, typed event/label model.

Primary path (`parse_bundle`): reads Unity's serialized ``MonoBehaviour``
TypeTree (``lines`` + ``ManagedReferencesRegistry`` ``references``) via
UnityPy.  This extracts **all** typed fields — strings, floats, ints, bools,
vectors, colors, enums, dynamic expressions — for standard
``Naninovel.Commands`` classes **and** custom ``Assembly-CSharp`` commands.

Legacy path (`parse_raw`): kept for raw-byte fallback / backwards
compatibility when only raw MonoBehaviour bytes are available.
"""
from __future__ import annotations

import os
import struct
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

COMMAND_PREFIX = "Naninovel.Commands"
RUNTIME_NAME = "Elringus.Naninovel.Runtime"
METADATA = {
    "Naninovel",
    RUNTIME_NAME,
    COMMAND_PREFIX,
    "Naninovel.UI",
    "Assembly-CSharp",
}
LABEL_LINE_OFFSET = 1000

_INTERNAL_PARAM_KEYS = {"playbackSpot"}
_BOOL_PARAM_NAMES = {
    "Wait", "Loop", "Visible", "Immediate", "Reset", "Remove",
    "WaitForInput", "Append", "ChangeAppearance", "SkipMovie",
    "FadeOut", "Stop", "Default", "Auto", "Block",
}

_ALLOWED_PUNCT = {
    0x2018, 0x2019, 0x201C, 0x201D, 0x2026, 0x2014, 0x2013, 0x00B7, 0x00D7,
    0x2192, 0x2665, 0x2661, 0x2605, 0x2606, 0x266A, 0x266B, 0xFE0F, 0x2764,
    0x2705, 0x274C, 0x2B50, 0x00A0, 0x200B,
}


def _ok_string(s: str) -> bool:
    if not s:
        return False
    for ch in s:
        o = ord(ch)
        if ch in "\t\r\n":
            continue
        if 32 <= o < 127:
            continue
        if 0x4E00 <= o <= 0x9FFF:
            continue
        if 0x3000 <= o <= 0x303F:
            continue
        if 0xFF00 <= o <= 0xFFEF:
            continue
        if 0x3040 <= o <= 0x30FF:
            continue
        if o in _ALLOWED_PUNCT:
            continue
        return False
    return True


def extract_strings(raw: bytes) -> list[tuple[int, str]]:
    """Return (length-prefix offset, text) for all plausible UTF-8 strings."""
    out: list[tuple[int, str]] = []
    i = 0
    n = len(raw)
    while i < n - 4:
        length = struct.unpack_from("<I", raw, i)[0]
        if 0 < length <= 30000 and i + 4 + length <= n:
            try:
                s = raw[i + 4:i + 4 + length].decode("utf-8")
            except UnicodeDecodeError:
                i += 1
                continue
            if _ok_string(s):
                out.append((i, s))
                i += 4 + length
                continue
        i += 1
    return out


def _aligned_end(off: int, s: str) -> int:
    end = off + 4 + len(s.encode("utf-8"))
    return (end + 3) & ~3


def _u32(raw: bytes, off: int) -> int:
    return struct.unpack_from("<I", raw, off)[0]


def _u64(raw: bytes, off: int) -> int:
    return struct.unpack_from("<Q", raw, off)[0]


def _clean_number(v: Any) -> Any:
    if isinstance(v, float):
        return round(v, 5)
    return v


def _unwrap_value(val: Any, key_name: str = "") -> Any:
    if isinstance(val, dict):
        # Unity Color
        if set(val.keys()) == {"r", "g", "b", "a"}:
            return [_clean_number(val["r"]), _clean_number(val["g"]), _clean_number(val["b"]), _clean_number(val["a"])]
        # Unity Vector3 / Vector2
        if set(val.keys()) == {"x", "y", "z"}:
            return [_clean_number(val["x"]), _clean_number(val["y"]), _clean_number(val["z"])]
        if set(val.keys()) == {"x", "y"}:
            return [_clean_number(val["x"]), _clean_number(val["y"])]
        # Naninovel NamedString / NamedFloat / NamedBoolean
        if "name" in val and "value" in val and len(val) == 2:
            name = _unwrap_value(val["name"])
            inner = _unwrap_value(val["value"])
            return {"name": name, "value": inner}
        # Nested nullable wrapper
        if "hasValue" in val and "value" in val:
            if not val.get("hasValue"):
                dyn = val.get("dynamicValue") or {}
                expr = dyn.get("ValueText") or ""
                return {"expr": expr} if expr else None
            dyn = val.get("dynamicValue") or {}
            expr = dyn.get("ValueText") or ""
            if expr:
                return {"expr": expr}
            return _unwrap_value(val["value"], key_name)
        return {k: _unwrap_value(v, k) for k, v in val.items()}
    if isinstance(val, list):
        return [_unwrap_value(item, key_name) for item in val]
    if isinstance(val, int) and key_name in _BOOL_PARAM_NAMES and val in (0, 1):
        return bool(val)
    return _clean_number(val)


def _extract_params(data: dict[str, Any]) -> dict[str, Any]:
    """Unwrap all assigned Naninovel Parameter<T> fields from a command dict."""
    params: dict[str, Any] = {}
    for k, v in data.items():
        if k in _INTERNAL_PARAM_KEYS:
            continue
        if isinstance(v, dict) and "hasValue" in v:
            dyn = v.get("dynamicValue") or {}
            expr = (dyn.get("ValueText") or "").strip() if isinstance(dyn, dict) else ""
            if expr:
                params[k] = {"expr": expr}
                continue
            if not v.get("hasValue"):
                continue
            unwrapped = _unwrap_value(v.get("value"), k)
            # Some Naninovel BooleanParameters store 0/1 ints; normalize explicit booleans.
            if k in _BOOL_PARAM_NAMES and isinstance(unwrapped, int) and unwrapped in (0, 1):
                unwrapped = bool(unwrapped)
            params[k] = unwrapped
        elif v not in (None, "", []):
            params[k] = _unwrap_value(v, k)
    return params


def _legacy_fields_from_params(cls: str, params: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
    """Populate pre_fields/post_fields/fields for backwards compatibility with
    helpers originally written against the string-pool parser."""
    cond = params.get("ConditionalExpression")
    pre: list[str] = [cond] if isinstance(cond, str) and cond.strip() else []
    post: list[str] = []

    if cls == "AddChoice":
        for k in ("ChoiceSummary", "ButtonPath", "HandlerId", "GotoPath", "SetExpression"):
            v = params.get(k)
            if isinstance(v, str) and v != "":
                post.append(v)
    elif cls == "Goto":
        path = params.get("Path")
        if isinstance(path, dict) and "name" in path:
            if path.get("name"):
                post.append(str(path["name"]))
            if path.get("value"):
                post.append(str(path["value"]))
        elif isinstance(path, str):
            post.append(path)
    elif cls in ("BeginIf", "ElseIf"):
        expr = params.get("Expression")
        if isinstance(expr, str):
            post.append(expr)
    elif cls == "SetCustomVariable":
        expr = params.get("Expression")
        if isinstance(expr, str):
            post.append(expr)
    elif cls == "Spawn":
        path = params.get("Path")
        if isinstance(path, str):
            post.append(path)
        sp = params.get("Params")
        if isinstance(sp, list):
            for x in sp:
                if x is not None:
                    post.append(str(x))
    elif cls == "PrintText":
        for k in ("Text", "AuthorId", "PrinterId"):
            v = params.get(k)
            if isinstance(v, str) and v != "":
                post.append(v)
    else:
        for k, v in params.items():
            if k == "ConditionalExpression":
                continue
            if isinstance(v, str) and v != "":
                post.append(v)
            elif isinstance(v, dict) and "name" in v and "value" in v:
                if v.get("name"):
                    post.append(str(v["name"]))
                if v.get("value"):
                    post.append(str(v["value"]))
    return pre + post, pre, post


@dataclass
class ScriptEvent:
    index: int
    id: str
    line: int
    cls: str
    fields: list[str]
    pre_fields: list[str]
    post_fields: list[str]
    offset: int
    script_id: str
    namespace: str = COMMAND_PREFIX
    inline_index: int = 0
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_runtime_dict(self) -> dict[str, Any]:
        """Compact representation consumed by the Ren'Py scene engine."""
        out: dict[str, Any] = {"cls": self.cls, "line": self.line}
        if self.namespace and self.namespace != COMMAND_PREFIX:
            out["ns"] = self.namespace
        if self.inline_index:
            out["inline"] = self.inline_index
        if self.params:
            out["params"] = self.params
        return out


@dataclass
class ScriptLabel:
    name: str
    line: int
    offset: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScriptFlowNode:
    kind: str  # "label" | "event"
    line: int
    name: str | None = None
    event_index: int | None = None
    cls: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParsedScript:
    file: str
    script_id: str
    labels: list[ScriptLabel] = field(default_factory=list)
    events: list[ScriptEvent] = field(default_factory=list)
    nodes: list[ScriptFlowNode] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    parser: str = "typetree"

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "script_id": self.script_id,
            "parser": self.parser,
            "labels": [x.to_dict() for x in self.labels],
            "events": [x.to_dict() for x in self.events],
            "nodes": [x.to_dict() for x in self.nodes],
            "warnings": self.warnings,
        }

    def to_runtime_dict(self) -> dict[str, dict[str, Any]]:
        """Return ``{event_id: {cls, line, params, ...}}`` for O(1) lookup."""
        return {ev.id: ev.to_runtime_dict() for ev in self.events}

    def label_map(self) -> dict[str, ScriptLabel]:
        return {x.name: x for x in self.labels}


def parse_typetree(tree: dict[str, Any], file: str = "") -> ParsedScript:
    """Parse a Unity ``Script`` MonoBehaviour TypeTree dict losslessly."""
    script_id = str(tree.get("m_Name") or "").strip()
    refs_list = (tree.get("references") or {}).get("RefIds") or []
    refs: dict[int, dict[str, Any]] = {r["rid"]: r for r in refs_list}
    result = ParsedScript(file=file, script_id=script_id, parser="typetree")

    def add_command_rid(rid: int) -> None:
        ref = refs.get(rid)
        if not ref:
            result.warnings.append(f"missing command rid {rid}")
            return
        rtype = ref.get("type") or {}
        cls = str(rtype.get("class") or "")
        ns = str(rtype.get("ns") or COMMAND_PREFIX)
        data = ref.get("data") or {}
        spot = data.get("playbackSpot") or {}
        line = int(spot.get("lineIndex", 0))
        inline_idx = int(spot.get("inlineIndex", 0))
        if not result.script_id and spot.get("scriptName"):
            result.script_id = str(spot["scriptName"])
        params = _extract_params(data)
        fields, pre, post = _legacy_fields_from_params(cls, params)
        ev_idx = len(result.events)
        ev = ScriptEvent(
            index=ev_idx,
            id=f"{result.script_id}:E{ev_idx:04d}",
            line=line,
            cls=cls,
            fields=fields,
            pre_fields=pre,
            post_fields=post,
            offset=rid,
            script_id=result.script_id,
            namespace=ns,
            inline_index=inline_idx,
            params=params,
        )
        result.events.append(ev)
        result.nodes.append(ScriptFlowNode(kind="event", line=line, event_index=ev_idx, cls=cls))

    for lref in tree.get("lines") or []:
        rid = lref.get("rid")
        if rid not in refs:
            continue
        obj = refs[rid]
        lcls = (obj.get("type") or {}).get("class") or ""
        data = obj.get("data") or {}
        if lcls == "LabelScriptLine":
            name = str(data.get("labelText") or "")
            line = int(data.get("lineIndex", 0))
            result.labels.append(ScriptLabel(name=name, line=line, offset=rid))
            result.nodes.append(ScriptFlowNode(kind="label", line=line, name=name))
        elif lcls == "CommandScriptLine":
            cmd_ref = data.get("command") or {}
            cmd_rid = cmd_ref.get("rid")
            if cmd_rid is not None and cmd_rid in refs:
                add_command_rid(cmd_rid)
        elif lcls == "GenericTextScriptLine":
            for ic in data.get("inlinedCommands") or []:
                cmd_rid = ic.get("rid")
                if cmd_rid is not None and cmd_rid in refs:
                    add_command_rid(cmd_rid)
        # EmptyScriptLine and CommentScriptLine are intentionally skipped.

    # Re-index IDs if script_id was filled late from playbackSpot.
    if result.script_id:
        for i, ev in enumerate(result.events):
            ev.script_id = result.script_id
            ev.id = f"{result.script_id}:E{i:04d}"

    seen_labels: set[str] = set()
    for lab in result.labels:
        if lab.name and lab.name in seen_labels:
            result.warnings.append(f"duplicate label {lab.name!r}")
        seen_labels.add(lab.name)

    if not result.script_id:
        result.warnings.append("could not determine script id")
    return result


def parse_bundle(path: str) -> ParsedScript:
    import UnityPy
    env = UnityPy.load(path)
    mb_objs = [o for o in env.objects if str(o.type) == "114"]
    fname = os.path.basename(path)
    if len(mb_objs) == 1:
        try:
            tree = mb_objs[0].read_typetree()
            if isinstance(tree, dict) and "lines" in tree and "references" in tree:
                return parse_typetree(tree, fname)
        except Exception as exc:
            raise ValueError(f"{fname}: TypeTree decode failed: {exc}") from exc
    raw = b"".join(o.get_raw_data() for o in mb_objs)
    return parse_raw(raw, fname)


def _script_id_vote(strings: list[tuple[int, str]], marks: list[int], raw: bytes) -> tuple[str, Counter]:
    votes: Counter = Counter()
    for k in marks:
        nxt = len(strings)
        for j in range(k + 3, min(nxt, k + 24)):
            off, s = strings[j]
            if len(s) > 60 or s in METADATA or s.startswith("#"):
                continue
            end = _aligned_end(off, s)
            if end + 4 <= len(raw):
                v = _u32(raw, end)
                if 1 <= v <= 10000:
                    votes[s] += 1
    return (votes.most_common(1)[0][0] if votes else ""), votes


def parse_raw(raw: bytes, file: str = "") -> ParsedScript:
    """Legacy fallback parser using the MonoBehaviour UTF-8 string pool."""
    strings = extract_strings(raw)
    command_marks = [
        k for k in range(len(strings) - 3)
        if strings[k + 1][1] == COMMAND_PREFIX and strings[k + 2][1] == RUNTIME_NAME
    ]
    script_id, votes = _script_id_vote(strings, command_marks, raw)
    result = ParsedScript(file=file, script_id=script_id, parser="raw")

    label_items: list[tuple[int, int, str, int]] = []
    for k in range(len(strings) - 4):
        if (strings[k][1] == "LabelScriptLine"
                and strings[k + 1][1] == "Naninovel"
                and strings[k + 2][1] == RUNTIME_NAME):
            off, name = strings[k + 4]
            end = _aligned_end(off, name)
            if end + 8 > len(raw):
                result.warnings.append(f"label {name!r} truncated at {off}")
                continue
            line = _u64(raw, end) - LABEL_LINE_OFFSET
            label_items.append((line, strings[k][0], name, strings[k][0]))
    label_items.sort(key=lambda x: (x[0], x[1]))
    seen_labels: set[str] = set()
    for line, off, name, _ in label_items:
        if name in seen_labels and name:
            result.warnings.append(f"duplicate label {name!r}")
        seen_labels.add(name)
        result.labels.append(ScriptLabel(name=name, line=line, offset=off))

    raw_events: list[ScriptEvent] = []
    for k in command_marks:
        cls = strings[k][1]
        sid_j = None
        for j in range(k + 3, min(len(strings), k + 30)):
            if strings[j][1] == script_id:
                sid_j = j
                break
        if sid_j is None:
            result.warnings.append(f"no script id in {cls} at {strings[k][0]}")
            continue
        off, sid = strings[sid_j]
        line = _u32(raw, _aligned_end(off, sid))
        pre = [s for _, s in strings[k + 3:sid_j] if s not in METADATA and s != script_id]
        next_mark = next((m for m in command_marks if m > k), len(strings))
        post = [s for _, s in strings[sid_j + 1:next_mark] if s not in METADATA and s != script_id]
        fields = pre + post
        raw_events.append(ScriptEvent(
            index=0,
            id="",
            line=line,
            cls=cls,
            fields=fields,
            pre_fields=pre,
            post_fields=post,
            offset=strings[k][0],
            script_id=script_id,
        ))

    raw_order = [e.offset for e in raw_events]
    raw_events.sort(key=lambda e: (e.line, e.offset))
    if [e.offset for e in raw_events] != raw_order:
        result.warnings.append("raw command order differed from line order; re-sorted")
    for i, ev in enumerate(raw_events):
        ev.index = i
        ev.id = f"{script_id}:E{i:04d}"
    result.events = raw_events

    nodes: list[ScriptFlowNode] = []
    li = 0
    ei = 0
    while li < len(result.labels) or ei < len(result.events):
        if ei >= len(result.events):
            lab = result.labels[li]
            nodes.append(ScriptFlowNode(kind="label", line=lab.line, name=lab.name))
            li += 1
            continue
        if li >= len(result.labels):
            ev = result.events[ei]
            nodes.append(ScriptFlowNode(kind="event", line=ev.line, event_index=ev.index, cls=ev.cls))
            ei += 1
            continue
        lab = result.labels[li]
        ev = result.events[ei]
        if (lab.line, 0) <= (ev.line, 0):
            nodes.append(ScriptFlowNode(kind="label", line=lab.line, name=lab.name))
            li += 1
        else:
            nodes.append(ScriptFlowNode(kind="event", line=ev.line, event_index=ev.index, cls=ev.cls))
            ei += 1
    result.nodes = nodes

    if not result.script_id:
        result.warnings.append("could not vote a script id")
    if votes and result.script_id:
        coverage = votes.get(result.script_id, 0) / max(1, len(command_marks))
        if coverage < 0.8:
            result.warnings.append(f"script id {result.script_id!r} covers only {coverage:.0%} of commands")
    for ev in result.events:
        if ev.line < 0:
            result.warnings.append(f"negative line for {ev.id}: {ev.line}")
    return result


def parse_all(scripts_dir: str) -> list[ParsedScript]:
    names = sorted(f for f in os.listdir(scripts_dir) if f.endswith(".bundle"))
    return [parse_bundle(os.path.join(scripts_dir, f)) for f in names]

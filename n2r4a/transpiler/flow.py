"""Build the global label/jump graph and resolve cross-script targets."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any

from .commands import parse_choice, parse_goto
from .script import ParsedScript, ScriptLabel


def safe_ident(text: str) -> str:
    s = re.sub(r"[^0-9A-Za-z_]", "_", text or "")
    s = re.sub(r"_+", "_", s).strip("_")
    if not s:
        s = "script_" + text.encode("utf8").hex() if text else "script"
    if s[0].isdigit():
        s = "s_" + s
    return s


def _is_control(text: str) -> bool:
    return not (text or "").replace("\r", "").replace("\n", "").replace("\t", "").strip()


@dataclass
class ResolvedTarget:
    script: str
    label: str | None
    ambiguous: bool = False


class ScriptRegistry:
    def __init__(self, scripts: list[ParsedScript]):
        self.scripts = {s.script_id: s for s in scripts}
        self.by_lower = {sid.lower(): sid for sid in self.scripts}
        self.labels: dict[tuple[str, str], list[ScriptLabel]] = defaultdict(list)
        for s in scripts:
            for lab in s.labels:
                self.labels[(s.script_id, lab.name)].append(lab)
        # Route scripts (e.g. Chapter1_RouteA) jump to bare labels
        # that live in their parent script.  Naninovel's
        # label lookup is broader than "current script only", so keep the
        # longest existing script-id prefix as the parent fallback.
        self.parents: dict[str, str] = {}
        for s in scripts:
            prefixes = [p for p in self.scripts if p != s.script_id and s.script_id.startswith(p + "_")]
            if prefixes:
                self.parents[s.script_id] = max(prefixes, key=len)
        # Unique, readable synthetic Ren'Py names.
        self.script_ident: dict[str, str] = {}
        used: set[str] = set()
        for s in scripts:
            base = "pk_" + safe_ident(s.script_id)
            candidate = base
            n = 2
            while candidate in used:
                candidate = f"{base}_{n}"
                n += 1
            used.add(candidate)
            self.script_ident[s.script_id] = candidate

    def entry_label(self, script_id: str) -> str:
        return self.script_ident[script_id] + "__entry"

    def label_id(self, script_id: str, line: int) -> str:
        return self.script_ident[script_id] + f"__L{line}"

    def label_occurrences(self, script_id: str, name: str) -> list[ScriptLabel]:
        return self.labels.get((script_id, name), [])

    def resolve_single(self, current: str, target: str) -> ResolvedTarget | None:
        t = (target or "").strip()
        if not t or _is_control(t):
            return None
        if t.startswith("."):
            name = t[1:]
            occ = self.label_occurrences(current, name)
            if occ:
                return ResolvedTarget(current, name, len(occ) > 1)
            return None
        if self.label_occurrences(current, t):
            return ResolvedTarget(current, t, len(self.label_occurrences(current, t)) > 1)
        # Bare labels are resolved through the parent route script, then by a
        # unique label elsewhere in the game (Naninovel allows cross-script
        # label lookup for route scripts).
        parent = self.parents.get(current)
        if parent and self.label_occurrences(parent, t):
            return ResolvedTarget(parent, t, len(self.label_occurrences(parent, t)) > 1)
        matches = [sid for (sid, name), occ in self.labels.items() if name == t and occ]
        if len(matches) == 1:
            return ResolvedTarget(matches[0], t)
        if len(matches) > 1:
            # Ambiguous global label: keep the first source-order match, but
            # flag it for the report.
            return ResolvedTarget(matches[0], t, True)
        if t in self.scripts:
            return ResolvedTarget(t, None)
        low = t.lower()
        if low in self.by_lower:
            return ResolvedTarget(self.by_lower[low], None)
        if "." in t:
            pre, lab = t.rsplit(".", 1)
            if pre in self.scripts:
                if not lab or self.label_occurrences(pre, lab):
                    occ = self.label_occurrences(pre, lab) if lab else []
                    return ResolvedTarget(pre, lab or None, len(occ) > 1)
            if pre.lower() in self.by_lower:
                sid = self.by_lower[pre.lower()]
                if not lab or self.label_occurrences(sid, lab):
                    occ = self.label_occurrences(sid, lab) if lab else []
                    return ResolvedTarget(sid, lab or None, len(occ) > 1)
        return None

    def resolve_fields(self, current: str, fields: list[str]) -> ResolvedTarget | None:
        """Resolve a Goto target represented by one or two fields."""
        fields = [x for x in fields if x is not None]
        if not fields:
            return None
        if len(fields) >= 2:
            script = fields[0].strip()
            lab = fields[1].strip()
            # The second field is often a whitespace placeholder ("\r") for
            # "jump to script entry".
            if not _is_control(lab):
                if script in self.scripts or script.lower() in self.by_lower:
                    sid = script if script in self.scripts else self.by_lower[script.lower()]
                    occ = self.label_occurrences(sid, lab)
                    if occ:
                        return ResolvedTarget(sid, lab, len(occ) > 1)
                    # A label-less second field is not a label; if the script
                    # exists, keep the explicit script target but report the
                    # missing label to the caller.
                    return ResolvedTarget(sid, lab, False)
            if script in self.scripts:
                return ResolvedTarget(script, None)
            if script.lower() in self.by_lower:
                return ResolvedTarget(self.by_lower[script.lower()], None)
        return self.resolve_single(current, fields[0])


@dataclass
class JumpEdge:
    source_script: str
    source_event: str
    line: int
    kind: str  # goto | choice
    target_text: str
    target_script: str | None
    target_label: str | None
    resolved: bool
    option_index: int | None = None
    option_text: str | None = None
    condition: str | None = None
    sets: list[str] = field(default_factory=list)
    ambiguous: bool = False
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_graph(scripts: list[ParsedScript]) -> dict[str, Any]:
    reg = ScriptRegistry(scripts)
    jumps: list[JumpEdge] = []
    unresolved: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    duplicate_labels: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for s in scripts:
        for (sid, name), occ in reg.labels.items():
            if sid == s.script_id and len(occ) > 1:
                duplicate_labels.append({
                    "script": sid,
                    "label": name,
                    "lines": [x.line for x in occ],
                })

    for s in scripts:
        choice_ordinal = 0
        last_cls = None
        for ev in s.events:
            if ev.cls == "AddChoice":
                if last_cls != "AddChoice":
                    choice_ordinal = 0
                else:
                    choice_ordinal += 1
            else:
                choice_ordinal = 0
            last_cls = ev.cls
            if ev.cls in ("Goto", "Gosub"):
                fields = parse_goto(ev)
                target_text = ".".join(fields) if fields else ""
                res = reg.resolve_fields(s.script_id, fields)
                resolved = res is not None
                # A script+label target whose label does not exist is treated
                # as unresolved, not as "jump to entry".
                if res is not None and res.label is not None and not reg.label_occurrences(res.script, res.label):
                    resolved = False
                    res = None
                jump = JumpEdge(
                    source_script=s.script_id,
                    source_event=ev.id,
                    line=ev.line,
                    kind=ev.cls.lower(),
                    target_text=target_text,
                    target_script=res.script if res else None,
                    target_label=res.label if res else None,
                    resolved=resolved,
                    ambiguous=bool(res.ambiguous) if res else False,
                )
                jumps.append(jump)
                if not resolved:
                    unresolved.append({
                        "script": s.script_id,
                        "line": ev.line,
                        "event": ev.id,
                        "kind": "goto",
                        "target": target_text,
                        "fields": fields,
                    })
                elif res and res.ambiguous:
                    label_name = res.label or "<entry>"
                    ambiguous.append({
                        "source": ev.id,
                        "line": ev.line,
                        "target": f"{res.script}.{label_name}",
                        "candidates": [x.line for x in reg.label_occurrences(res.script, res.label)] if res.label else [],
                    })
            elif ev.cls == "AddChoice":
                info = parse_choice(ev)
                if info.get("error"):
                    errors.append({
                        "script": s.script_id,
                        "line": ev.line,
                        "event": ev.id,
                        "error": info["error"],
                        "post_fields": ev.post_fields,
                    })
                    continue
                target = info.get("target")
                if target:
                    res = reg.resolve_single(s.script_id, target)
                    resolved = res is not None
                    jump = JumpEdge(
                        source_script=s.script_id,
                        source_event=ev.id,
                        line=ev.line,
                        kind="choice",
                        target_text=target,
                        target_script=res.script if res else None,
                        target_label=res.label if res else None,
                        resolved=resolved,
                        option_index=choice_ordinal,
                        option_text=info.get("text"),
                        condition=info.get("condition") or None,
                        sets=list(info.get("sets") or []),
                        ambiguous=bool(res.ambiguous) if res else False,
                    )
                    jumps.append(jump)
                    if not resolved:
                        unresolved.append({
                            "script": s.script_id,
                            "line": ev.line,
                            "event": ev.id,
                            "kind": "choice",
                            "target": target,
                            "fields": ev.post_fields,
                        })
                    elif res and res.ambiguous:
                        ambiguous.append({
                            "source": ev.id,
                            "line": ev.line,
                            "target": f"{res.script}.{res.label or '<entry>'}",
                            "candidates": [x.line for x in reg.label_occurrences(res.script, res.label)] if res.label else [],
                        })

    # Inbound references and unreferenced content.
    inbound_labels: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    inbound_scripts: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for j in jumps:
        if not j.resolved or not j.target_script:
            continue
        ref = {
            "source_script": j.source_script,
            "source_event": j.source_event,
            "line": j.line,
            "kind": j.kind,
            "target_text": j.target_text,
        }
        inbound_scripts[j.target_script].append(ref)
        if j.target_label is not None:
            inbound_labels[(j.target_script, j.target_label)].append(ref)

    script_info = []
    for s in scripts:
        labels = []
        for lab in s.labels:
            labels.append({
                "name": lab.name,
                "line": lab.line,
                "id": reg.label_id(s.script_id, lab.line),
                "inbound": len(inbound_labels.get((s.script_id, lab.name), [])),
            })
        all_in = inbound_scripts.get(s.script_id, [])
        external_in = [r for r in all_in if r["source_script"] != s.script_id]
        script_info.append({
            "script_id": s.script_id,
            "file": s.file,
            "entry_label": reg.entry_label(s.script_id),
            "event_count": len(s.events),
            "label_count": len(s.labels),
            "labels": labels,
            "inbound": len(all_in),
            "external_inbound": len(external_in),
        })

    unreferenced_scripts = [
        {
            "script_id": x["script_id"],
            "file": x["file"],
            "event_count": x["event_count"],
            "self_inbound": x["inbound"],
        }
        for x in script_info if x["external_inbound"] == 0
    ]
    labels_without_inbound = [
        {"script": s.script_id, "label": lab.name, "line": lab.line}
        for s in scripts for lab in s.labels
        if (s.script_id, lab.name) not in inbound_labels
    ]

    graph = {
        "generator": "portkit.flow",
        "stats": {
            "scripts": len(scripts),
            "events": sum(len(s.events) for s in scripts),
            "labels": sum(len(s.labels) for s in scripts),
            "jumps": len(jumps),
            "unresolved": len(unresolved),
            "ambiguous": len(ambiguous),
            "duplicate_labels": len(duplicate_labels),
            "unreferenced_scripts": len(unreferenced_scripts),
            "labels_without_inbound": len(labels_without_inbound),
            "choice_errors": len(errors),
        },
        "scripts": script_info,
        "jumps": [j.to_dict() for j in jumps],
        "unresolved": unresolved,
        "ambiguous": ambiguous,
        "duplicate_labels": duplicate_labels,
        "unreferenced_scripts": unreferenced_scripts,
        "labels_without_inbound": labels_without_inbound,
        "choice_errors": errors,
    }
    return graph

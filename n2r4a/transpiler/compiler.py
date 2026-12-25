"""Generate a Ren'Py control-flow skeleton for every parsed script.

The skeleton preserves labels, jumps, if/elif/else, choices, conditional sets
and stop/return behaviour.  Non-flow commands are emitted as annotated
``pass`` statements, so the output is for flow validation and as a starting
point for content renderers; it is not a visual port.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .commands import (
    assignment_to_python,
    choice_text_to_renpy,
    cond_to_python,
    parse_choice,
    parse_goto,
    parse_if,
    parse_set,
)
from .flow import ScriptRegistry, safe_ident
from .script import ParsedScript


@dataclass
class SkeletonResult:
    files: dict[str, str] = field(default_factory=dict)  # filename -> text
    warnings: list[str] = field(default_factory=list)
    unresolved: list[dict[str, Any]] = field(default_factory=list)
    label_map: dict[str, dict[str, Any]] = field(default_factory=dict)


SUPPORTED_ENGINE_COMMANDS = {
    "PrintText", "ModifyCharacter", "ModifyTextPrinter", "HidePrinter",
    "PlaySfx", "Wait", "ModifyBackground", "AddChoice", "Stop",
    "HideActors", "StopSfx", "ResetText", "HideAllCharacters", "Spawn",
    "Goto", "Gosub", "Return", "WaitForInput", "ModifyCamera", "StopBgm", "SetCustomVariable",
    "DestroyAllSpawned", "Unlock", "Lock", "PlayBgm", "BeginIf", "EndIf",
    "AnimateActor", "ProcessInput", "ElseIf", "SkipInput", "DestroySpawned",
    "Else", "AppendLineBreak", "ClearBacklog", "PurgeRollback", "ShowUI",
    "HideUI", "HideAllActors", "ClearChoiceHandler", "ExitToTitle",
    "PlayMovie", "PlaySfxFast", "ShowToastUI", "Skip", "ShowActors", "InputCustomVariable",

}


class SkeletonCompiler:
    def __init__(self, scripts: list[ParsedScript], graph: dict[str, Any], mode: str = "skeleton"):
        self.scripts = scripts
        self.graph = graph
        self.mode = mode  # "skeleton" | "flow"
        self.reg = ScriptRegistry(scripts)
        self.by_id = {s.script_id: s for s in scripts}
        self.jumps: dict[tuple[str, str], dict[str, Any]] = {}
        for j in graph.get("jumps", []):
            self.jumps[(j["source_script"], j["source_event"])] = j

    def _target_label(self, jump: dict[str, Any]) -> str | None:
        if not jump.get("resolved") or not jump.get("target_script"):
            return None
        sid = jump["target_script"]
        label = jump.get("target_label")
        if label is None:
            return self.reg.entry_label(sid)
        occ = self.reg.label_occurrences(sid, label)
        if not occ:
            return None
        return self.reg.label_id(sid, occ[0].line)

    def _emit(self, out: list[str], indent: int, text: str) -> None:
        out.append("    " * indent + text)

    def _event_comment(self, ev) -> str:
        return f"{ev.id} {ev.cls}"

    def compile_script(self, s: ParsedScript) -> tuple[str, list[dict[str, Any]]]:
        out: list[str] = []
        warnings: list[str] = []
        unresolved: list[dict[str, Any]] = []
        reg = self.reg
        base = reg.script_ident[s.script_id]
        if self.mode == "flow":
            out.append(f"# portkit flow .rpy for {s.script_id} ({s.file})")
            out.append("# Thin control-flow + dialogue layer; scene commands dispatch to nani(event_id).")
        else:
            out.append(f"# portkit skeleton for {s.script_id} ({s.file})")
            out.append("# Generated from Naninovel command objects; non-flow events are pass stubs.")
        out.append(f"label {reg.entry_label(s.script_id)}:")
        out.append("    pass")
        indent = 0
        nodes = s.nodes
        i = 0
        last_event = None

        def emit(text: str, ind: int | None = None) -> None:
            self._emit(out, indent if ind is None else ind, text)

        while i < len(nodes):
            node = nodes[i]
            if node.kind == "label":
                lab_id = reg.label_id(s.script_id, node.line)
                emit(f"label {lab_id}:")
                # A pass inside the label gives Ren'Py a valid block while
                # keeping subsequent statements in the enclosing block.
                self._emit(out, indent + 1, "pass")
                i += 1
                continue

            ev = s.events[node.event_index]
            cls = ev.cls
            prev_event = last_event
            last_event = ev

            if cls == "BeginIf":
                cond = cond_to_python(parse_if(ev))
                emit(f"if {cond}:")
                self._emit(out, indent + 1, "pass")
                indent += 1
                i += 1
                continue
            if cls == "ElseIf":
                indent = max(0, indent - 1)
                emit(f"elif {cond_to_python(parse_if(ev))}:")
                self._emit(out, indent + 1, "pass")
                indent += 1
                i += 1
                continue
            if cls == "Else":
                indent = max(0, indent - 1)
                emit("else:")
                self._emit(out, indent + 1, "pass")
                indent += 1
                i += 1
                continue
            if cls == "EndIf":
                indent = max(0, indent - 1)
                i += 1
                continue

            if cls == "AddChoice":
                group = []
                while i < len(nodes) and nodes[i].kind == "event":
                    e2 = s.events[nodes[i].event_index]
                    if e2.cls != "AddChoice":
                        break
                    group.append(e2)
                    i += 1
                skipped_stop = False
                if i < len(nodes) and nodes[i].kind == "event":
                    e2 = s.events[nodes[i].event_index]
                    if e2.cls == "Stop":
                        skipped_stop = True
                        last_event = e2
                        i += 1
                emit("menu:")
                for ci, cev in enumerate(group):
                    info = parse_choice(cev)
                    jump = self.jumps.get((s.script_id, cev.id))
                    target = self._target_label(jump) if jump else None
                    if info.get("error"):
                        warnings.append(f"{s.script_id}:{cev.line}: choice parse error: {info['error']}")
                        emit(f'    # choice parse error: {info["error"]}')
                        emit('    "（选项解析失败）":')
                        emit("        pass")
                        continue
                    text = choice_text_to_renpy(info.get("text") or f"选项{ci + 1}")
                    cond = info.get("condition") or ""
                    opt = f'    "{text}"'
                    if cond:
                        opt += f" if {cond_to_python(cond)}"
                    opt += ":"
                    emit(opt)
                    body_indent = indent + 2
                    bset = info.get("sets") or []
                    for st in bset:
                        self._emit(out, body_indent, st)
                    if target:
                        self._emit(out, body_indent, f"jump {target}")
                    elif not bset:
                        self._emit(out, body_indent, "pass")
                    if target is None and jump and not jump.get("resolved"):
                        unresolved.append({"script": s.script_id, "event": cev.id, "line": cev.line,
                                           "target": jump.get("target_text")})
                        self._emit(out, body_indent, f"# unresolved choice target: {jump.get('target_text')}")
                        self._emit(out, body_indent, "return")
                # A choice group without a trailing Stop is valid (e.g. an
                # optional single choice inside an if block).
                continue

            if cls == "Return":
                emit("return")
                i += 1
                continue
            if cls in ("Goto", "Gosub"):
                fields = parse_goto(ev)
                jump = self.jumps.get((s.script_id, ev.id))
                target = self._target_label(jump) if jump else None
                if target:
                    action = "call" if cls == "Gosub" else "jump"
                    emit(f"{action} {target}")
                else:
                    warnings.append(f"{s.script_id}:{ev.line}: unresolved goto {fields}")
                    unresolved.append({"script": s.script_id, "event": ev.id, "line": ev.line,
                                       "target": ".".join(fields)})
                    emit(f"# unresolved goto {'.'.join(fields)}")
                    emit("return")
                i += 1
                continue

            if cls == "SetCustomVariable":
                info = parse_set(ev)
                cond = info.get("condition") or ""
                stmts = info.get("stmts") or []
                if not stmts:
                    emit(f"pass  # {self._event_comment(ev)} (no assignment)")
                elif cond:
                    emit(f"if {cond_to_python(cond)}:")
                    for st in stmts:
                        self._emit(out, indent + 1, st)
                    indent += 1
                    indent -= 1
                else:
                    for st in stmts:
                        emit(st)
                i += 1
                continue

            if cls == "ExitToTitle":
                # Route blocks separated by ExitToTitle must not fall through
                # into the next block.
                emit("return  # ExitToTitle")
                i += 1
                continue

            if cls == "Stop":
                # Stop after Goto is unreachable.  Stop after a choice group,
                # InputCustomVariable, or EndIf (closing a choice/goto block)
                # is a Naninovel wait/barrier, not a script return.
                if prev_event is not None and prev_event.cls in ("Goto", "AddChoice", "InputCustomVariable", "EndIf"):
                    i += 1
                    continue
                emit("return")
                i += 1
                continue

            # Flow mode emits native Ren'Py statements for dialogue/waits and
            # dispatches all scene commands by event ID to the runtime engine.
            if self.mode == "flow":
                params = getattr(ev, "params", None) or {}
                if cls == "PrintText":
                    raw_text = params.get("Text")
                    if isinstance(raw_text, dict) and "expr" in raw_text:
                        text = str(raw_text["expr"])
                    else:
                        text = str(raw_text or "")
                    text_lit = choice_text_to_renpy(text)
                    author = params.get("AuthorId")
                    if isinstance(author, str) and author.strip():
                        auth_lit = choice_text_to_renpy(author)
                        emit(f'$ nani_say("{ev.id}", "{auth_lit}", "{text_lit}")')
                    else:
                        emit(f'$ nani_say("{ev.id}", None, "{text_lit}")')
                    emit(f'narrator "{text_lit}"' if not (isinstance(author, str) and author.strip()) else f'nani_char "{text_lit}"')
                    i += 1
                    continue
                if cls == "WaitForInput":
                    emit("pause")
                    i += 1
                    continue
                if cls == "Wait":
                    wm = params.get("WaitMode")
                    if isinstance(wm, (int, float)) and wm > 0:
                        emit(f"pause {wm:.3g}")
                    elif isinstance(wm, str):
                        try:
                            sec = float(wm)
                            emit(f"pause {sec:.3g}" if sec > 0 else f'$ nani("{ev.id}")  # Wait')
                        except ValueError:
                            emit(f'$ nani("{ev.id}")  # Wait')
                    else:
                        emit(f'$ nani("{ev.id}")  # Wait')
                    i += 1
                    continue
                if cls == "ClearBacklog":
                    emit("$ _history_list.clear()")
                    i += 1
                    continue
                if cls == "PurgeRollback":
                    emit("$ renpy.block_rollback()")
                    i += 1
                    continue
                if cls in ("ClearChoiceHandler", "Skip", "AppendLineBreak"):
                    emit(f'$ nani("{ev.id}")  # {cls}')
                    i += 1
                    continue
                if cls not in SUPPORTED_ENGINE_COMMANDS:
                    warnings.append(f"{s.script_id}:{ev.line}: unsupported command {cls} ({ev.id})")
                    emit(f'$ nani("{ev.id}")  # {cls}')
                else:
                    emit(f'$ nani("{ev.id}")  # {cls}')
                i += 1
                continue

            # All other commands are non-flow stubs.
            emit(f"pass  # {self._event_comment(ev)}")
            i += 1

        if indent != 0:
            warnings.append(f"{s.script_id}: end-of-script indent {indent} != 0")
        out.append("")
        return "\n".join(out), warnings

    def compile_all(self) -> SkeletonResult:
        result = SkeletonResult()
        for s in self.scripts:
            text, warnings = self.compile_script(s)
            base = self.reg.script_ident[s.script_id]
            filename = f"{base}.rpy"
            result.files[filename] = text
            result.warnings.extend(warnings)
            result.label_map[s.script_id] = {
                "file": filename,
                "entry": self.reg.entry_label(s.script_id),
                "labels": [
                    {"name": l.name, "line": l.line, "id": self.reg.label_id(s.script_id, l.line)}
                    for l in s.labels
                ],
            }
        return result


def compile_skeletons(scripts: list[ParsedScript], graph: dict[str, Any]) -> SkeletonResult:
    return SkeletonCompiler(scripts, graph, mode="skeleton").compile_all()


def compile_flows(scripts: list[ParsedScript], graph: dict[str, Any]) -> SkeletonResult:
    return SkeletonCompiler(scripts, graph, mode="flow").compile_all()

"""Reconstruct the global graph before selecting scripts for a vertical slice."""
import ast
import json
import re
from .script import ParsedScript, ScriptEvent, ScriptFlowNode, ScriptLabel, _legacy_fields_from_params
from .flow import build_graph, safe_ident
from .compiler import compile_flows


def load_scripts(data):
    path = data / "scripts.json"
    index = json.loads(path.read_text("utf8")) if path.exists() else {
        p.stem: {} for p in sorted((data / "events").glob("*.json"))}
    for name, meta in index.items():
        if not re.fullmatch(r"[a-zA-Z0-9_]+", name):
            raise ValueError(f"Invalid event filename {name}")
        table = json.loads((data / "events" / (name + ".json")).read_text("utf8"))
        sid = meta.get("id", next(iter(table), name).split(":")[0])
        if safe_ident(sid) != name or any(c in sid for c in '"\\:\r\n'):
            raise ValueError(f"Invalid script id {sid}")
        script = ParsedScript(meta.get("file", name), sid)
        for eid, row in sorted(table.items(), key=lambda item: int(item[0].rsplit(":E", 1)[1])):
            if not eid.startswith(sid + ":E") or not eid[len(sid)+2:].isdigit():
                raise ValueError(f"Invalid event id {eid}")
            cls, params = row["cls"], row.get("params") or {}
            fields, pre, post = _legacy_fields_from_params(cls, params)
            i, line = len(script.events), row.get("line", len(script.nodes))
            script.events.append(ScriptEvent(i, eid, line, cls, fields, pre, post, i, sid, params=params))
            script.nodes.append(ScriptFlowNode("event", line, event_index=i, cls=cls))
        for pos, label, line in meta.get("labels", []):
            script.labels.append(ScriptLabel(label, line, pos))
            script.nodes.insert(pos, ScriptFlowNode("label", line, name=label))
        yield script


def infer_defaults(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("$ "):
            node = ast.parse(line[2:]).body[0]
            if isinstance(node, (ast.Assign, ast.AugAssign)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if isinstance(target, ast.Name):
                    val = getattr(node.value, "value", None)
                    values[target.id] = "" if isinstance(val, str) else False if isinstance(val, bool) else 0
        elif line.endswith(":") and (line.startswith(("if ", "elif ")) or '" if ' in line):
            expr = line.split("if ", 1)[1][:-1]
            tree = ast.parse(expr, mode="eval")
            call_funcs = {
                n.func.id for n in ast.walk(tree)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            }
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id not in call_funcs:
                    values.setdefault(node.id, 0)
        for name in re.findall(r'(?<!\[)\[([^\W\d]\w*)\]', line):
            values.setdefault(name, "")
    values.pop("persistent", None)
    return values


def emit_story_scripts(cfg, only_scripts=None):
    scripts = list(load_scripts(cfg.renpy_data_dir))
    opts = cfg.export
    allow = {s.casefold() for s in only_scripts or []}
    ids = [s.script_id for s in scripts]
    skip = set(opts.get("skip_scripts", []))
    selected = [sid for sid in ids if (sid.casefold() in allow if allow else sid not in skip)]
    missing = allow - {x.casefold() for x in selected}
    if missing or not selected or not any(s.events for s in scripts if s.script_id in selected):
        return dict(ok=False, error="No matching events. Run export --scripts first.", missing=sorted(missing))
    graph = build_graph(scripts)
    result = compile_flows(scripts, graph)
    story = cfg.renpy_story_dir
    story.mkdir(parents=True, exist_ok=True)
    entries = {sid: info["entry"] for sid, info in result.label_map.items()}
    entry = only_scripts[0] if only_scripts else opts.get("entry_script")
    entry = next((sid for sid in selected if sid.casefold() == (entry or selected[0]).casefold()), None)
    if not entry:
        return dict(ok=False, error="entry_script missing or excluded")
    files = {}
    for sid in selected:
        name = result.label_map[sid]["file"]
        text = result.files[name]
        for wrong, right in opts.get("aliases", {}).items():
            text = text.replace(f"[{wrong}]", f"[{right}]")
        for flag in opts.get("persistent_flags", []):
            text = re.sub(r"^([ ]*)\$ " + re.escape(flag) + r" = True$",
                          rf"\g<0>\n\1$ persistent.{flag} = True", text, flags=re.M)
        for rule in opts.get("flow_overrides", {}).get(sid, []):
            source = "\n".join(rule["match"])
            if text.count(source) != 1:
                raise ValueError(f"Expected exactly one flow override match in {sid}")
            text = text.replace(source, "\n".join(rule["replace"]))
        # Only drop straight-line commands behind unconditional jumps.
        text = re.sub(r'(?m)^(jump \w+\n)(?:\$ nani\("[^"]+"\)  # (?:ResetText|HidePrinter)\n)+', r'\1', text)
        files[name] = text + "\nreturn\n"
    body = "\n".join(files.values())
    if allow:
        body += "\n" + "\n".join(p.read_text("utf8") for p in story.glob("pk_*.rpy") if p.name not in files)
    defaults = infer_defaults(body)
    defaults.update(opts.get("variables", {}))
    support = story / "00_n2r4a.rpy"
    existing = "\n".join(p.read_text("utf8") for p in cfg.renpy_game_dir.rglob("*.rpy")
                         if p != support and p.parent != story)
    declared = set(re.findall(r"^(?:default|define)\s+(\w+)", existing, re.M))
    declared |= set(re.findall(r"^\s*def\s+(\w+)\s*\(", existing, re.M))
    lines = ["# Generated by N2R4A"]
    for var, value in sorted(defaults.items()):
        if not var.isidentifier() or var in {"persistent", "renpy", "config", "store"}:
            raise ValueError(f"Invalid variable {var}")
        if var not in declared:
            rhs = f"bool(persistent.{var})" if var in opts.get("persistent_flags", []) else repr(value)
            lines.append(f"default {var} = {rhs}")
    if not re.search(r"^label start\s*[:(]", existing, re.M):
        lines.extend(["label start:", "    scene bg black", "    $ nani_reset_state()", "    jump " + entries[entry]])
    for sid in opts.get("return_scripts", []):
        if sid in entries and sid not in selected:
            lines.extend(["label " + entries[sid] + ":", "    return"])
    external = sorted({j["target_script"] for j in graph["jumps"] if j["source_script"] in selected
                       and j["target_script"] and j["target_script"] not in selected
                       and j["target_script"] not in opts.get("return_scripts", [])})
    if allow:
        for sid in external:
            if not (story / result.label_map[sid]["file"]).exists():
                for label in [entries[sid]] + [v["id"] for v in result.label_map[sid]["labels"]]:
                    lines.extend([f"label {label}:", "    return  # slice boundary"])
    errors = [j for j in graph["unresolved"] if j["script"] in selected]
    if errors or graph["choice_errors"] or (not allow and external):
        return dict(ok=False, unresolved=errors, external=external, choice_errors=graph["choice_errors"])
    for name, content in files.items():
        (story / name).write_text(content, "utf8")
    support.write_text("\n".join(lines) + "\n", "utf8")
    return dict(ok=True, entry=entry, emitted_count=len(files), emitted=list(files), graph=graph["stats"],
                unresolved=errors, external=external, warnings=[w for w in result.warnings
                if not any(f"unsupported command {k} (" in w for k in opts.get("custom_commands", []))])

"""Export compact runtime tables and the label positions omitted from them."""
import json
from ..transpiler.flow import safe_ident
from ..transpiler.script import parse_bundle


def export_events(root, data):
    paths = sorted((root / "scripts").rglob("*.bundle"))
    if not paths:
        raise ValueError(f"No script bundles in {root / 'scripts'}")
    events = data / "events"
    events.mkdir(parents=True, exist_ok=True)
    index = {}
    names = set()
    count = 0
    for path in paths:
        script = parse_bundle(str(path))
        name = safe_ident(script.script_id)
        if not script.script_id or name.casefold() in names:
            raise ValueError(f"Missing or duplicate script id in {path}")
        if script.parser != "typetree":
            raise ValueError(f"No typed command parameters in {path}. Check Unity version/type trees.")
        names.add(name.casefold())
        index[name] = dict(id=script.script_id, file=script.file, warnings=script.warnings,
                           labels=[[i, n.name, n.line] for i, n in enumerate(script.nodes) if n.kind == "label"])
        (events / (name + ".json")).write_text(json.dumps(script.to_runtime_dict(), ensure_ascii=False), "utf8")
        count += len(script.events)
    (data / "scripts.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), "utf8")
    return {"scripts": len(index), "events": count}

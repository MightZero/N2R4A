"""Read-only regression comparison. Pass paths to new and reference game/ directories."""
import argparse
import difflib
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_text("utf8"))


def statements(path):
    return [line.split("  #")[0] for line in path.read_text("utf8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def compare(new, reference):
    tables = list((reference / "data/events").glob("*.json"))
    scripts = list((reference / "story").glob("pk_*.rpy"))
    mismatches = [p.name for p in tables if load(p) != load(new / "data/events" / p.name)]
    changes = {}
    for path in scripts:
        before = statements(path)
        after = statements(new / "story" / path.name)
        if after[-1:] == ["return"]:
            after.pop()
        if before != after:
            changes[path.name] = list(difflib.unified_diff(before, after, n=0, lineterm=""))
    assets = {}
    for path in (reference / "data").glob("unity_*_index.json"):
        old = load(path)
        current = load(new / "data" / path.name)
        keys = set(old.get("videos", old))
        now = set(current.get("videos", current))
        assets[path.stem] = dict(keys=len(now), missing=sorted(keys-now), added=sorted(now-keys))
    return dict(tables=len(tables), mismatches=mismatches, chapters=len(scripts), changes=changes, assets=assets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    result = compare(args.new, args.reference)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["tables"] or not result["chapters"] or result["mismatches"] or any(
        v["missing"] for v in result["assets"].values()
    ):
        raise SystemExit(1)

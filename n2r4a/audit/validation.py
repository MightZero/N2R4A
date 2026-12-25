"""Fail visibly, retain valid neighbours and report every affected file."""
import json
import math
import re
from collections import defaultdict


def read_object(path, problems):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                problems.append(f"{path}: duplicate JSON key {key!r}")
            obj[key] = value
        return obj

    def finite(token):
        number = float(token)
        if not math.isfinite(number):
            raise ValueError(f"non-finite number {token}")
        return number

    try:
        value = json.loads(path.read_text("utf-8-sig"),object_pairs_hook=pairs,
                           parse_constant=finite,parse_float=finite)
        if not isinstance(value,dict):
            raise ValueError("expected JSON object")
        return value
    except (OSError,ValueError,RecursionError) as exc:
        problems.append(f"{path}: {exc}")
        return {}


def event_tables(cfg, problems, warnings):
    for path in sorted(cfg.renpy_events_dir.glob("*.json")):
        events = read_object(path,problems)
        if not events:
            problems.append(f"{path.name}: empty or invalid event table")
        valid = {}
        for index,(eid,event) in enumerate(events.items()):
            at = f"{path.name}:{eid}"
            if not isinstance(event,dict) or not isinstance(event.get("cls"),str) or not event["cls"].strip():
                problems.append(f"{at}: missing command or invalid event")
                continue
            if not eid.endswith(f":E{index:04d}"):
                warnings.append(f"{at}: nonconsecutive ID, expected E{index:04d}")
            if type(event.get("line")) is not int:
                warnings.append(f"{at}: missing or invalid source line")
            p = event.get("params",{})
            if not isinstance(p,dict):
                problems.append(f"{at}: invalid params")
                continue
            for key in ("ScenePosition","Position","Rotation","Scale"):
                if key in p and not isinstance(p[key],list):
                    warnings.append(f"{at}: non-vector {key}={p[key]!r}")
            if "IdAndAppearance" in p and not isinstance(p["IdAndAppearance"],dict):
                problems.append(f"{at}: invalid IdAndAppearance")
                continue
            if "UINames" in p and not isinstance(p["UINames"],(str,list)):
                problems.append(f"{at}: invalid UINames")
                continue
            for key,value in p.items():
                if isinstance(value,dict) and "expr" in value and not value["expr"]:
                    warnings.append(f"{at}: empty expression {key}")
                if key == "AvatarFile" and (not isinstance(value,str) or not (cfg.renpy_game_dir/value).is_file()):
                    problems.append(f"{at}: missing avatar {value}")
            valid[eid] = event
        yield path,valid


def handler_coverage(cfg, counts, warnings):
    registered = defaultdict(list)
    stubs = set()
    for folder in ("engine","adapter"):
        for path in sorted((cfg.renpy_game_dir/folder).rglob("*.rpy")):
            source = path.read_text("utf8")
            empty = set(re.findall(r"(?m)^ +def (\w+)\([^\n]*\):\s*\n +(?:return (?:True|False|None)|pass)\s*$",source))
            for i,line in enumerate(source.splitlines(),1):
                match = re.match(r"""\s*nani_register(?:_custom_cmd)?\(["'](\w+)["'],\s*(.*)""",line)
                if not match:
                    continue
                key,handler = match.groups()
                registered[key].append(f"{path.name}:{i}")
                if handler.split(")")[0].strip() in empty or re.match(r"lambda .*?:\s*(?:True|False|None)\s*\)",handler):
                    stubs.add(key)
                    warnings.append(f"{path.name}:{i}: placeholder handler {key}")
    flow = set("AddChoice BeginIf ElseIf Else EndIf SetCustomVariable Stop Goto Gosub Return PrintText Wait WaitForInput ExitToTitle ClearBacklog PurgeRollback".split())
    partial = set("PlaySfxFast ModifyCharacter ModifyBackground ModifyTextPrinter PlayMovie ProcessInput ShowUI HideUI AnimateActor SkipInput".split())
    result = {}
    for key,n in sorted(counts.items()):
        if key in stubs:
            status = "placeholder"
        elif key in flow:
            status = "compiler"
        elif not registered[key]:
            status = "unverified"
        elif key in partial:
            status = "partial"
        else:
            status = "registered"
        if status in ("placeholder","partial","unverified") or len(registered[key])>1:
            warnings.append(f"{key}: {status}, {n} events, registrations={registered[key]}")
        result[key] = {"status":status,"events":n,"registrations":registered[key]}
    return result


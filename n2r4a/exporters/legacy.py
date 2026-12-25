"""Legacy ResourceManager script records. Never infer fields from printable bytes."""
import json
import math
import re
import struct

from ..transpiler.flow import safe_ident
from .legacy_actor import ActorRecord, decode_record


def _string(value):
    data = value.encode("utf8")
    return struct.pack("<I", len(data)) + data + bytes(-len(data) % 4)


MARKER = _string("Naninovel.Commands") + _string("Elringus.Naninovel.Runtime")


def records(raw, script, schemas=None):
    markers = [m.start() for m in re.finditer(re.escape(MARKER), raw)]
    if not markers:
        raise ValueError(f"{script}: missing command table")
    starts = []
    for pos in markers:
        matches = []
        for offset in range(max(0, pos-260), pos-4, 4):
            n = struct.unpack_from("<I",raw,offset)[0]
            if 1 <= n <= 255 and offset+4+((n+3)&~3) == pos:
                token = raw[offset+4:offset+4+n]
                if re.fullmatch(rb"[A-Za-z_]\w*", token):
                    matches.append((offset,token.decode("ascii")))
        if len(matches)!=1:
            raise ValueError(f"{script}: ambiguous header at {pos}")
        starts.append(matches[0])
    for i,(offset,cls) in enumerate(starts):
        limit = starts[i+1][0]-8 if i+1 < len(starts) else len(raw)
        try:
            line,params,end = decode_record(raw,markers[i]+len(MARKER),script,cls,(schemas or {}).get(cls))
        except (ValueError, KeyError, struct.error) as exc:
            raise ValueError(f"{script}:E{i:04d} {cls} invalid layout: {exc}") from exc
        if end != limit:
            raise ValueError(f"{script}:E{i:04d} {cls} boundary mismatch {end} != {limit}")
        yield f"{script}:E{i:04d}", {"cls":cls,"line":line,"params":params,"source":"structured"}


def character_metadata(raw):
    """Read legacy parallel ids/metas arrays with validated GUID and pivot blocks."""
    r = ActorRecord(raw,28)
    if r.text() != "CharactersConfiguration":
        raise ValueError("Wrong configuration header")
    x,y,z = struct.unpack_from("<fff",raw,r.offset+12)
    if not (0 <= x <= 1 and 0 <= y <= 1 and math.isfinite(z)):
        raise ValueError("Invalid character defaults")
    blocks = list(re.finditer(rb"\x24\0\0\0[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}",raw))
    count = len(blocks)-1
    if count <= 0:
        raise ValueError("Missing actor metadata")
    names = []
    for match in re.finditer(re.escape(struct.pack("<I",count)),raw):
        if not blocks[0].end() < match.start() < blocks[1].start():
            continue
        r.offset = match.end()
        ids = [r.text() for _ in range(count)]
        if r.read("I") != count or not all(ids) or len(set(ids)) != count:
            raise ValueError("Mismatched character arrays")
        names = ids
        break
    if not names:
        raise ValueError("Missing character identifiers")
    actors = {}
    for name,block in zip(names,blocks[1:],strict=True):
        px,py,ppu = struct.unpack_from("<fff",raw,block.end()+8)
        if not (0 <= px <= 1 and 0 <= py <= 1 and 0 < ppu < 1e6):
            raise ValueError(f"Invalid pivot or PPU for {name}")
        actors[name] = {"pivot":[round(px,6),round(py,6)],"ppu":ppu}
    return {"default_position":[round(x,6),round(y,6),z],"actors":actors}


def export_legacy(cfg, data_dir):
    import UnityPy
    data = cfg.renpy_data_dir
    events_dir = cfg.renpy_events_dir
    events_dir.mkdir(exist_ok=True,parents=True)
    manager, = [o for o in UnityPy.load(str(data_dir/"globalgamemanagers")).objects if o.type.name=="ResourceManager"]
    objs = {o.path_id:o for o in UnityPy.load(str(data_dir/"resources.assets")).objects}
    assets = manager.read_typetree()["m_Container"]
    avatars, sources, scripts, tables = {}, [], {}, {}
    warnings = []
    metadata = None
    for path,ref in assets:
        key = path.lower()
        if not key.startswith(("naninovel/avatar/","naninovel/scripts/","naninovel/configuration/charactersconfiguration")):
            continue
        obj = objs[int(ref["m_PathID"])]
        if key.startswith("naninovel/scripts/"):
            sources.append((path,obj))
        elif key.endswith("/charactersconfiguration"):
            metadata = character_metadata(obj.get_raw_data())
        elif obj.type.name=="Sprite":
            token = key.split("/",2)[-1].replace("/","_")
            if not re.fullmatch(r"[\w.()-]+",token) or token in avatars:
                raise ValueError(f"Ambiguous avatar {path}")
            filename = f"images/avatar/{token}.png"
            out = cfg.renpy_game_dir/filename
            out.parent.mkdir(exist_ok=True,parents=True)
            obj.read().image.save(out)
            avatars[token] = {"file":filename}
    if not sources:
        raise ValueError("No legacy scripts found")
    if not metadata:
        warnings.append("No CharactersConfiguration. Check default pivots and scaling.")
    for path,obj in sorted(sources):
        raw = obj.get_raw_data()
        sid = ActorRecord(raw,28).text()
        name = safe_ident(sid)
        if not re.fullmatch(r"[\w .()-]+",sid) or name.casefold() in {k.casefold() for k in scripts}:
            raise ValueError(f"Invalid or duplicate script {sid!r} at {path}")
        events = dict(records(raw,sid,cfg.export.get("legacy_fields")))
        issues = []
        if any(v["cls"] in ("Goto","Gosub") and (v["params"].get("Path") or {}).get("value") for v in events.values()):
            issues.append(f"{sid}: legacy label positions unavailable; validate jump targets")
        active = {}
        for eid,ev in events.items():
            p = ev["params"]
            if p.get("ConditionalExpression"):
                issues.append(f"{eid}: conditional command requires flow review")
            for field,value in list(p.items()):
                if isinstance(value,dict) and "expr" in value:
                    issues.append(f"{eid}: dynamic {field} requires runtime resolution")
            if ev["cls"]=="ModifyCharacter":
                actor = (p.get("IdAndAppearance") or {}).get("name") or p.get("Id")
                avatar = p.get("AvatarTexturePath")
                if isinstance(actor,str) and isinstance(avatar,str):
                    token = avatar.lower().replace("/","_")
                    token = cfg.export.get("avatar_aliases",{}).get(token,token)
                    active.pop(actor,None)
                    if token in avatars:
                        active[actor] = avatars[token]["file"]
                        p["AvatarFile"] = active[actor]
                    elif token:
                        issues.append(f"{eid}: missing avatar {avatar}")
            if ev["cls"]=="PrintText" and isinstance(p.get("AuthorId"),str) and p["AuthorId"] in active:
                p["AvatarFile"] = active[p["AuthorId"]]
        scripts[name] = dict(id=sid,file=f"resources.assets#{obj.path_id}",warnings=issues,labels=[])
        tables[name] = events
        warnings.extend(issues)
    def dump(path,obj):
        path.write_text(json.dumps(obj,ensure_ascii=False,indent=1,allow_nan=False),"utf8")
    for sid,events in tables.items():
        dump(events_dir/(sid+".json"),events)
    dump(data/"scripts.json",scripts)
    dump(data/"unity_avatars_index.json",avatars)
    dump(data/"character_metadata.json",metadata or {})
    return dict(scripts=len(tables),events=sum(map(len,tables.values())),avatars=len(avatars)), warnings


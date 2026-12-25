from __future__ import annotations
import logging
def print_log(message, **kwargs):
    logging.getLogger(__name__).debug(message)

import glob
import json
import os
import re
from collections import Counter
from pathlib import Path

import UnityPy
from PIL import Image
from .unity_assets import _save_image

TARGET_CANVAS = 2048


def _addr_key(bundle_path: Path) -> str:
    return re.sub(r"_[0-9a-f]{32}$", "", bundle_path.stem)


_COMP_TOKEN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_/]*(?:[>+\-][A-Za-z0-9_/]*|[+\-])$")


def _looks_like_composition(expr: str) -> bool:
    """Return True if *expr* looks like a Naninovel layered composition expression."""
    parts = [p.strip() for p in expr.split(",") if p.strip()]
    if not parts:
        return False
    return all(_COMP_TOKEN_RE.fullmatch(p) for p in parts) and any(
        op in expr for op in (">", "+", "-")
    )


def export_bundle(bundle_path: Path, GAME_DIR: Path, force: bool = False) -> dict | None:
    actor_key = _addr_key(bundle_path).lower()
    img_out_dir = GAME_DIR / "images" / "characters" / "layers" / actor_key
    data_out_path = GAME_DIR / "data" / "layers" / f"{actor_key}.json"

    if not force and data_out_path.exists():
        try:
            existing = json.loads(data_out_path.read_text(encoding="utf-8"))
            if existing.get("layers"):
                print_log(f"[skip] {actor_key}: already exported ({len(existing['layers'])} layers)", flush=True)
                return existing
        except Exception as exc:
            import warnings as _warnings
            _warnings.warn(f"{data_out_path}: {exc!r}", RuntimeWarning)
            pass

    env = UnityPy.load(str(bundle_path))
    objs = {o.path_id: o for o in env.objects}
    go, tr, sr, spr, tex = {}, {}, {}, {}, {}
    for pid, o in objs.items():
        t = str(o.type)
        try:
            if t == "1":
                go[pid] = o.read()
            elif t == "4":
                tr[pid] = o.read()
            elif t == "212":
                sr[pid] = o.read()
            elif t == "213":
                spr[pid] = o.read()
            elif t == "28":
                tex[pid] = o.read()
        except Exception as exc:
            import warnings as _warnings
            _warnings.warn(f"{bundle_path}: {exc!r}", RuntimeWarning)
            pass

    if not sr:
        print_log(f"[skip] {actor_key}: no SpriteRenderers in {bundle_path.name}", flush=True)
        return None

    go2tr = {t.m_GameObject.m_PathID: tid for tid, t in tr.items()}

    def path_info(gid):
        names = [go[gid].m_Name]
        t = tr[go2tr[gid]]
        z = float(t.m_LocalPosition.z)
        while t.m_Father and t.m_Father.m_PathID and t.m_Father.m_PathID in tr:
            ft = tr[t.m_Father.m_PathID]
            fgid = ft.m_GameObject.m_PathID
            names.append(go[fgid].m_Name)
            z += float(ft.m_LocalPosition.z)
            t = ft
        return "/".join(reversed(names)), z

    # Detect most common root prefix among SpriteRenderers
    root_counts: Counter[str] = Counter()
    for s in sr.values():
        gid = s.m_GameObject.m_PathID
        if gid in go2tr:
            full, _ = path_info(gid)
            if "/" in full:
                root_counts[full.split("/", 1)[0]] += 1
    if not root_counts:
        print_log(f"[skip] {actor_key}: no hierarchical SpriteRenderers", flush=True)
        return None
    root_name = root_counts.most_common(1)[0][0]

    # Extract compositionMap from LayeredCharacterBehaviour MonoBehaviour
    comp_map: dict[str, str] = {}
    for o in objs.values():
        if str(o.type) == "114":
            try:
                tt = o.read_typetree()
                cmap = tt.get("compositionMap")
                if isinstance(cmap, list):
                    for item in cmap:
                        if isinstance(item, dict) and item.get("Key") and item.get("Composition"):
                            comp_map[str(item["Key"]).strip()] = str(item["Composition"]).strip()
            except Exception as exc:
                import warnings as _warnings
                _warnings.warn(f"{bundle_path}: {exc!r}", RuntimeWarning)
                pass
            if not comp_map:
                raw = o.get_raw_data()
                runs = [r.decode("ascii") for r in re.findall(rb"[ -~]{2,}", raw)]
                for i, r in enumerate(runs[:-1]):
                    nxt = runs[i + 1]
                    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", r) and _looks_like_composition(nxt):
                        comp_map[r] = nxt

    img_out_dir.mkdir(parents=True, exist_ok=True)
    data_out_path.parent.mkdir(parents=True, exist_ok=True)

    tex_exported: dict[int, tuple[str, list[int]]] = {}
    layers_meta: dict[str, dict] = {}
    tex_idx = 0

    for pid, s in sr.items():
        gid = s.m_GameObject.m_PathID
        if gid not in go2tr:
            continue
        full, z = path_info(gid)
        if not full.startswith(root_name + "/"):
            continue
        lpath = full[len(root_name) + 1:]
        sp_id = s.m_Sprite.m_PathID
        if sp_id not in spr:
            continue
        tx_id = spr[sp_id].m_RD.texture.m_PathID
        if tx_id not in tex:
            continue

        if tx_id not in tex_exported:
            img = tex[tx_id].image.convert("RGBA")
            w, h = img.size
            scale = TARGET_CANVAS / float(max(w, h))
            bbox = img.getbbox()
            if not bbox:
                tex_exported[tx_id] = ("", [0, 0])
            else:
                cr = img.crop(bbox)
                nw = max(1, int(round(cr.width * scale)))
                nh = max(1, int(round(cr.height * scale)))
                if abs(scale - 1.0) > 1e-4:
                    cr = cr.resize((nw, nh), Image.Resampling.LANCZOS)
                nx = int(round(bbox[0] * scale))
                ny = int(round(bbox[1] * scale))
                fname = f"t_{tex_idx:03d}.avif"
                tex_idx += 1
                fname = _save_image(cr, img_out_dir / fname).name
                rel = f"images/characters/layers/{actor_key}/{fname}"
                tex_exported[tx_id] = (rel, [nx, ny])

        rel_file, pos = tex_exported[tx_id]
        if not rel_file:
            continue
        layers_meta[lpath] = {
            "file": rel_file,
            "pos": pos,
            "z": round(z, 4),
            "order": int(getattr(s, "m_SortingOrder", 0)),
        }

    # Determine native Unity world units from Sprite.rect.width / m_PixelsToUnits
    world_units = 70.0
    for s_obj in spr.values():
        ppu = float(getattr(s_obj, "m_PixelsToUnits", 0.0) or 0.0)
        rw = float(getattr(s_obj.m_Rect, "width", 0.0) or 0.0)
        if ppu > 0.0 and rw > 0.0:
            world_units = round(rw / ppu, 4)
            break

    manifest = {
        "actor": root_name,
        "canvas": [TARGET_CANVAS, TARGET_CANVAS],
        "world_units": world_units,
        "comp_map": comp_map,
        "layers": layers_meta,
    }
    data_out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print_log(
        f"[export_layered] {actor_key} ({root_name}): {tex_idx} unique AVIF layers, "
        f"{len(layers_meta)} layer paths, {len(comp_map)} presets -> {data_out_path.name}",
        flush=True,
    )
    return manifest



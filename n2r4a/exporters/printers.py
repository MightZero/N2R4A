from __future__ import annotations
import logging
def print_log(message, **kwargs):
    logging.getLogger(__name__).debug(message)

import glob
import hashlib
import json
import os
import re
from pathlib import Path

import UnityPy
from PIL import Image
from .unity_assets import _save_image

def _safe_filename(name: str, digest: str) -> str:
    s = re.sub(r"[^0-9A-Za-z_]+", "_", name or "sprite").strip("_").lower()
    if not s:
        s = "sprite"
    return f"{s}_{digest[:8]}.avif"


def _measure_body_box(im: Image.Image) -> list[float]:
    """Measure normalized [x0, y0, x1, y1] of the bright white interior body of a bubble."""
    rgba = im.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    # Find bright interior pixels (near-white & opaque)
    xs, ys = [], []
    # Sample every 2px for speed
    step = 2 if max(w, h) > 200 else 1
    for y in range(0, h, step):
        row_cnt = 0
        for x in range(0, w, step):
            r, g, b, a = px[x, y]
            if a >= 220 and r >= 230 and g >= 230 and b >= 220:
                row_cnt += 1
        if row_cnt >= max(4, (w // step) // 6):
            ys.append(y)
    if not ys:
        return [0.1, 0.1, 0.9, 0.9]
    y0, y1 = min(ys), max(ys)
    mid_y_lo = y0 + (y1 - y0) * 0.25
    mid_y_hi = y0 + (y1 - y0) * 0.75
    for x in range(0, w, step):
        col_cnt = 0
        for y in range(int(mid_y_lo), int(mid_y_hi) + 1, step):
            r, g, b, a = px[x, y]
            if a >= 220 and r >= 230 and g >= 230 and b >= 220:
                col_cnt += 1
        if col_cnt >= max(2, int((mid_y_hi - mid_y_lo) / step * 0.45)):
            xs.append(x)
    if not xs:
        return [0.1, round(y0 / h, 4), 0.9, round(y1 / h, 4)]
    x0, x1 = min(xs), max(xs)
    return [
        round(x0 / w, 4),
        round(y0 / h, 4),
        round(x1 / w, 4),
        round(y1 / h, 4),
    ]


def _classify_kind(pid: str, has_bubble: bool) -> str:
    low = pid.lower()
    if not has_bubble:
        if "poetry" in low:
            return "poetry"
        if "chat" in low:
            return "chat"
        return "narr"
    if low.startswith("q_"):
        return "q"
    if "roar" in low:
        return "roar"
    if low.startswith("round_"):
        return "round"
    return "bubble"


def build_manifest(TP_DIR: Path, GAME_DIR: Path, check_only: bool = False) -> dict:
    OUT_IMG_DIR = GAME_DIR / "images" / "ui" / "printers"
    OUT_MANIFEST = GAME_DIR / "data" / "printer_manifest.json"
    bundles = sorted(glob.glob(str(TP_DIR / "*.bundle")))
    if not check_only:
        OUT_IMG_DIR.mkdir(parents=True, exist_ok=True)
        OUT_MANIFEST.parent.mkdir(parents=True, exist_ok=True)

    # Collect canonical case-sensitive PrinterIds used across all 50 scripts
    canonical_ids: dict[str, str] = {}
    for fn in glob.glob(str(GAME_DIR / "data" / "events" / "*.json")):
        try:
            d = json.load(open(fn, encoding="utf-8"))
        except Exception as exc:
            import warnings as _warnings
            _warnings.warn(f"{fn}: {exc!r}", RuntimeWarning)
            continue
        for ev in d.values():
            if not isinstance(ev, dict):
                continue
            cls = ev.get("cls")
            p = ev.get("params") or {}
            if cls == "ModifyTextPrinter":
                id_app = p.get("IdAndAppearance")
                u = p.get("Id") or (id_app.get("name") if isinstance(id_app, dict) else None)
                if u:
                    s = str(u).strip()
                    canonical_ids[s.lower()] = s
            elif cls == "PrintText":
                u = p.get("PrinterId")
                if u:
                    s = str(u).strip()
                    canonical_ids[s.lower()] = s

    # Deduplicate exported textures by PNG raw RGBA md5
    exported_by_hash: dict[str, tuple[str, list[int], list[float]]] = {}
    printers: dict[str, dict] = {}

    for b in bundles:
        env = UnityPy.load(b)
        gos, rts, sprites, mbs = {}, {}, {}, []
        for obj in env.objects:
            t = obj.type.name
            if t == "GameObject":
                gos[obj.path_id] = obj.read()
            elif t == "RectTransform":
                rts[obj.path_id] = obj.read()
            elif t == "Sprite":
                sprites[obj.path_id] = obj.read()
            elif t == "MonoBehaviour":
                try:
                    mbs.append((obj.path_id, obj.read_typetree()))
                except Exception as exc:
                    import warnings as _warnings
                    _warnings.warn(f"{b}: {exc!r}", RuntimeWarning)
                    pass

        rt_by_go = {rt.m_GameObject.path_id: rt for rt in rts.values()}

        def get_path(gid: int) -> str:
            parts, cur = [], gid
            while cur in gos:
                parts.append(gos[cur].m_Name)
                rt = rt_by_go.get(cur)
                if not rt or not rt.m_Father.path_id:
                    break
                prt = rts.get(rt.m_Father.path_id)
                if not prt:
                    break
                cur = prt.m_GameObject.path_id
            return "/".join(reversed(parts))

        # Addressable key from bundle filename (always unique across all 120 bundles)
        addr_key = re.sub(r"_[0-9a-f]{32}$", "", Path(b).stem)

        roots = [
            go.m_Name for gid, go in gos.items()
            if gid in rt_by_go and not rt_by_go[gid].m_Father.path_id and not go.m_Name.startswith("InputIndicator")
        ]
        root_name = roots[0] if roots else addr_key
        pid = canonical_ids.get(addr_key.lower()) or (root_name if root_name.lower() == addr_key.lower() else addr_key)

        content_w = 650.0
        content_scale = [0.8, 0.8]
        padding = [50, 50, 50, 70]
        font_size = 50
        bold = False
        color_hex = "#1f1f1f"
        align = "center"
        appearances: dict[str, dict] = {}

        # Extract Content rect
        for gid, go in gos.items():
            p = get_path(gid)
            if p == f"{root_name}/Content":
                rt = rt_by_go.get(gid)
                if rt:
                    if rt.m_SizeDelta.x > 1.0:
                        content_w = round(float(rt.m_SizeDelta.x), 2)
                    sx, sy = float(rt.m_LocalScale.x), float(rt.m_LocalScale.y)
                    if sx > 0.01 and sy > 0.01:
                        content_scale = [round(sx, 4), round(sy, 4)]

        # Extract Image (Left/Right), LayoutGroup (TextPanel), Text (DialogueText)
        for _, tt in mbs:
            gid = (tt.get("m_GameObject") or {}).get("m_PathID", 0)
            if gid not in gos:
                continue
            p = get_path(gid)
            name = gos[gid].m_Name

            if "m_Padding" in tt and p.endswith("/Content/TextPanel"):
                pad = tt["m_Padding"]
                padding = [
                    int(pad.get("m_Left", 50)),
                    int(pad.get("m_Right", 50)),
                    int(pad.get("m_Top", 50)),
                    int(pad.get("m_Bottom", 70)),
                ]

            if "m_FontData" in tt and p.endswith("/DialogueText"):
                fd = tt["m_FontData"]
                font_size = int(fd.get("m_FontSize", 50) or 50)
                bold = int(fd.get("m_FontStyle", 0)) in (1, 3)
                al = int(fd.get("m_Alignment", 4))
                align = "left" if al in (0, 3, 6) else ("right" if al in (2, 5, 8) else "center")
                c = tt.get("m_Color") or {}
                r = max(0, min(255, int(round(float(c.get("r", 0.0)) * 255))))
                g = max(0, min(255, int(round(float(c.get("g", 0.0)) * 255))))
                bl = max(0, min(255, int(round(float(c.get("b", 0.0)) * 255))))
                color_hex = f"#{r:02x}{g:02x}{bl:02x}"

            if "m_Sprite" in tt and name in ("Left", "Right") and p.endswith(f"/Content/{name}"):
                sp_id = (tt["m_Sprite"] or {}).get("m_PathID", 0)
                sp = sprites.get(sp_id)
                if not sp:
                    continue
                im = sp.image.convert("RGBA")
                digest = hashlib.md5(im.tobytes() + f"{im.size}".encode()).hexdigest()
                if digest not in exported_by_hash:
                    fname = _safe_filename(sp.m_Name, digest)
                    rel = f"images/ui/printers/{fname}"
                    if not check_only:
                        rel = _save_image(im, OUT_IMG_DIR / fname).relative_to(GAME_DIR).as_posix()
                    body_box = _measure_body_box(im)
                    exported_by_hash[digest] = (rel, [im.width, im.height], body_box)
                rel, native_size, body_box = exported_by_hash[digest]
                rt = rt_by_go.get(gid)
                pos = [round(float(rt.m_AnchoredPosition.x), 2), round(float(rt.m_AnchoredPosition.y), 2)] if rt else [0.0, 0.0]
                sd = [round(float(rt.m_SizeDelta.x), 2), round(float(rt.m_SizeDelta.y), 2)] if rt else [0.0, 0.0]
                flip_x = bool(rt and float(rt.m_LocalScale.x) < 0.0)
                appearances[name] = {
                    "file": rel,
                    "native_size": native_size,
                    "pos": pos,
                    "size_delta": sd,
                    "flip_x": flip_x,
                    "body_box": body_box,
                }

        has_bubble = bool(appearances)
        kind = _classify_kind(pid, has_bubble)
        entry = {
            "kind": kind,
            "content_width": content_w,
            "content_scale": content_scale,
            "padding": padding,
            "font_size": font_size,
            "bold": bold,
            "color": color_hex,
            "align": align,
        }
        if has_bubble:
            entry["appearances"] = appearances
        printers[pid] = entry

    manifest = {
        "version": 1,
        "count": len(printers),
        "unique_sprites": len(exported_by_hash),
        "printers": dict(sorted(printers.items())),
    }

    if not check_only:
        with open(OUT_MANIFEST, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

    by_kind: dict[str, int] = {}
    for info in printers.values():
        by_kind[info["kind"]] = by_kind.get(info["kind"], 0) + 1
    print_log(f"Printers: {len(printers)} | Unique sprites exported: {len(exported_by_hash)} | By kind: {by_kind}")
    return manifest



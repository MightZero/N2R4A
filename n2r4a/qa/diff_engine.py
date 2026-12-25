"""Visual (side-by-side + heatmap + MAD/RMSE) and numeric actor/camera state diff engine."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw


def compare_images(unity_png: Path, renpy_png: Path, out_dir: Path, label: str = "") -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    def load(path):
        with Image.open(path) as im:
            if "A" in im.getbands() and im.getchannel("A").getbbox() is None:
                raise ValueError(f"Fully transparent screenshot: {path}")
            return im.convert("RGB")
    im_u, im_r = load(unity_png), load(renpy_png)
    if im_u.size != im_r.size:
        im_r = im_r.resize(im_u.size, Image.Resampling.LANCZOS)

    w, h = im_u.size
    diff = ImageChops.difference(im_u, im_r)
    histogram = diff.histogram()
    n = w * h * 3
    mad = round(sum(i % 256 * count for i, count in enumerate(histogram)) / n, 3)
    rmse = round(math.sqrt(sum((i % 256)**2 * count for i, count in enumerate(histogram)) / n), 3)
    heat = diff.point([min(255, i * gain) for gain in (4, 2, 2) for i in range(256)])
    heat_path = out_dir / "heatmap.png"
    heat.save(heat_path)

    # Side-by-side composite
    sbs = Image.new("RGB", (w * 2, h))
    sbs.paste(im_u, (0, 0))
    sbs.paste(im_r, (w, 0))
    draw = ImageDraw.Draw(sbs)
    draw.rectangle([8, 8, 260, 42], fill=(0, 0, 0))
    draw.rectangle([w + 8, 8, w + 260, 42], fill=(0, 0, 0))
    draw.text((16, 16), f"Unity {label}".strip(), fill=(255, 255, 255))
    draw.text((w + 16, 16), f"Ren'Py {label}".strip(), fill=(255, 255, 255))
    sbs_path = out_dir / "side_by_side.png"
    sbs.save(sbs_path)

    metrics = {
        "ok": True,
        "resolution": [w, h],
        "mad": mad,
        "rmse": rmse,
        "side_by_side": str(sbs_path),
        "heatmap": str(heat_path),
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


def compare_states(unity_state: dict[str, Any], renpy_state: dict[str, Any]) -> dict[str, Any]:
    """Compare live Unity `/state` vs Ren'Py `n2r4a_export_live_state()` payloads."""
    u_chars = {c["id"]: c for c in (unity_state.get("characters") or []) if isinstance(c, dict) and c.get("id")}
    if "actors" in renpy_state and "characters" not in renpy_state:
        renpy_state = dict(renpy_state, characters=[dict(actor, id=key) for key, actor in renpy_state["actors"].items() if actor.get("visible", True)])
    r_chars = {c["id"]: c for c in (renpy_state.get("characters") or []) if isinstance(c, dict) and c.get("id")}

    missing_in_renpy = sorted(set(u_chars) - set(r_chars))
    extra_in_renpy = sorted(set(r_chars) - set(u_chars))
    u_bg = {v["id"] for v in unity_state.get("backgrounds", []) if v.get("id")}
    r_bg = {v["id"] for v in renpy_state.get("backgrounds", []) if v.get("id")}
    shared = []
    for cid in sorted(set(u_chars) & set(r_chars)):
        shared.append({
            "id": cid,
            "unity": u_chars[cid],
            "renpy": r_chars[cid],
        })

    uc, rc = unity_state.get("camera") or {}, renpy_state.get("camera") or {}
    offset = uc.get("offset") or [None, None]
    delta = {}
    for key, value in (("x", offset[0]), ("y", offset[1]), ("zoom", uc.get("zoom"))):
        if isinstance(value, (float, int)) and isinstance(rc.get(key), (float, int)):
            delta[key] = round(rc[key] - value, 6)
    return {
        "ok": True,
        "camera": {
            "renpy_minus_unity": delta,
            "unity": unity_state.get("camera"),
            "renpy": renpy_state.get("camera"),
        },
        "missing_in_renpy": missing_in_renpy,
        "extra_in_renpy": extra_in_renpy,
        "missing_backgrounds": sorted(u_bg - r_bg),
        "extra_backgrounds": sorted(r_bg - u_bg),
        "shared_characters": shared,
        "renpy_warnings": renpy_state.get("warnings") or [],
    }


def generate_markdown_report(input_dir: Path, out_md: Path) -> dict[str, Any]:
    """Aggregate all per-scene `metrics.json` & `state_diff.json` into a readable Markdown QA report."""
    rows: list[str] = [
        "# N2R4A Visual & State QA Report",
        "",
        "| Scene | MAD | RMSE | Missing Chars | Extra Chars | Warnings |",
        "| :--- | ---: | ---: | :--- | :--- | ---: |",
    ]
    count = 0
    for mpath in sorted(input_dir.rglob("metrics.json")):
        scene_dir = mpath.parent
        m = json.loads(mpath.read_text(encoding="utf-8"))
        sd_path = scene_dir / "state_diff.json"
        sd = json.loads(sd_path.read_text(encoding="utf-8")) if sd_path.exists() else {}
        rows.append(
            f"| `{scene_dir.name}` | {m.get('mad', '-')} | {m.get('rmse', '-')} "
            f"| {', '.join(sd.get('missing_in_renpy') or []) or '-'} "
            f"| {', '.join(sd.get('extra_in_renpy') or []) or '-'} "
            f"| {len(sd.get('renpy_warnings') or [])} |"
        )
        count += 1

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return {"ok": count > 0, "scenes_reported": count, "report_path": str(out_md)}

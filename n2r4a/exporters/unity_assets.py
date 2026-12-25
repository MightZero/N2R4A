"""Generic Unity / Naninovel Addressables asset exporter (images -> AVIF/PNG, audio -> OGG)."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from n2r4a.config import ProjectConfig
from n2r4a.probe.inspector import _find_data_dir, _find_naninovel_aa_dir


def _addr_key(bundle_path: Path) -> str:
    return re.sub(r"_[0-9a-f]{32}$", "", bundle_path.stem)


def _safe_slug(name: str) -> str:
    s = re.sub(r"[^0-9A-Za-z_]+", "_", name or "").strip("_").lower()
    h = hashlib.md5((name or "").encode("utf-8")).hexdigest()[:8]
    return f"{s[:40]}_{h}" if s else f"a_{h}"


def _save_image(img: Any, out_path: Path, fmt: str = "avif", quality: int = 70) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "avif":
        try:
            img.save(out_path, format="AVIF", quality=quality)
            return out_path
        except Exception as exc:
            import warnings as _warnings
            _warnings.warn(f"{out_path}: {exc!r}", RuntimeWarning)
            pass
    png_path = out_path.with_suffix(".png")
    img.save(png_path, format="PNG")
    return png_path


def export_assets(cfg, *args, **kwargs):
    import warnings
    report = cfg.renpy_data_dir / "export_diagnostics.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    result = {"ok": False, "errors": ["Export interrupted"]}
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always", RuntimeWarning)
        try:
            result = _export_assets(cfg, *args, **kwargs)
        except Exception as exc:
            result["errors"] = [f"{type(exc).__name__}: {exc}"]
            raise
        finally:
            result.setdefault("warnings", []).extend(
                f"{item.filename}:{item.lineno}: {item.message}" for item in captured)
            report.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str),"utf8")
    return result


def _export_assets(
    cfg: ProjectConfig,
    export_props: bool = True,
    export_bgs: bool = True,
    export_audio: bool = True,
    *, scripts=False, layers=False, printers=False, videos=False, resources=False, unlockables=False,
) -> dict[str, Any]:
    """Export Naninovel Addressable bundles into `renpy_project_dir/game/` and build JSON indices."""
    import UnityPy
    from .events import export_events
    data_dir = _find_data_dir(cfg.unity_game_dir)
    root = _find_naninovel_aa_dir(data_dir)
    game, data = cfg.renpy_game_dir, cfg.renpy_data_dir
    data.mkdir(parents=True, exist_ok=True)
    counts, errors, warnings = {}, [], []

    # Pure ResourceManager fallback for non-Addressables Unity builds (e.g. resources.assets + globalgamemanagers)
    if not root:
        if not data_dir or not ((data_dir / "resources.assets").exists() or (data_dir / "data.unity3d").exists()):
            raise ValueError("No Addressables root or resources.assets found")
        if scripts and not any((export_props,export_bgs,export_audio,resources,printers,layers,unlockables,videos)):
            from .legacy import export_legacy
            counts, warnings = export_legacy(cfg, data_dir)
            return {"ok": True, "source":"resources", "counts":counts, "warnings":warnings}
        from .resources import export_resources
        extra, failures = export_resources(
            data_dir,
            game,
            cfg,
            want_audio=export_audio or resources,
            want_unlockables=unlockables or resources,
        )
        counts.update(extra)
        errors.extend(failures)
        if scripts:
            from .legacy import export_legacy
            extracted, issues = export_legacy(cfg, data_dir)
            counts.update(extracted)
            warnings.extend(issues)
        if printers and not (data / "printer_manifest.json").exists():
            warnings.append("ResourceManager printer layout needs a profile or a manifest")
        if layers:
            warnings.append("ResourceManager layered rigs not verified by the sprite export")
        build_indices(data)
        return {
            "ok": not errors and any(counts.values()),
            "source": "resources",
            "counts": counts,
            "warnings": warnings,
            "errors": errors,
        }
    if scripts:
        counts.update(export_events(root, data))
    if printers:
        from .printers import build_manifest
        counts["printers"] = build_manifest(root / "textprinters", game)["count"]
    if layers:
        from .layers import export_bundle
        counts["layers"] = sum(bool(export_bundle(b, game, force=True))
                               for b in sorted((root / "characters").glob("*.bundle")))
    if videos:
        from .videos import export_videos
        counts["videos"] = export_videos(root / "backgrounds", game / "video",
                                         data / "unity_videos_index.json", force=True)["count"]

    def save_index(category, index):
        counts[category] = len(index)
        (data / f"unity_{category}_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), "utf8")

    def textures(kind, folder, category):
        index = {}
        for b in sorted((root / kind).rglob("*.bundle")):
            if b.parent == root / kind and kind == "characters":
                continue
            actor = b.parent.name.lower() if b.parent != root / kind else "mainbackground"
            app = _addr_key(b).lower()
            try:
                objects = list(UnityPy.load(str(b)).objects)
                sprites = [o.read() for o in objects if o.type.name == "Sprite" and category == "props"]
                textures = [o.read() for o in objects if o.type.name == "Texture2D"]
                pivot = [0.5, 0.5]
                if sprites:
                    sp = max(sprites, key=lambda x: x.m_Rect.width * x.m_Rect.height)
                    pivot = [sp.m_Pivot.x, sp.m_Pivot.y]
                    im = sp.image
                elif textures:
                    im = max(textures, key=lambda x: x.m_Width * x.m_Height).image
                else:
                    continue
                fmt = cfg.export.get("image_format", "avif")
                dest = game / "images" / folder / "unity" / _safe_slug(actor) / (_safe_slug(app) + "." + fmt)
                out = _save_image(im, dest, fmt, int(cfg.export.get("image_quality", 70)))
                index[f"{actor}|{app}"] = dict(file=out.relative_to(game).as_posix(), size=im.size,
                    pivot=pivot, wide=im.width > cfg.design_resolution[0])
            except Exception as exc:
                errors.append(f"{b.name}: {exc}")
        save_index(category, index)

    if export_audio:
        index = {}
        for b in sorted((root / "audio").rglob("*.bundle")):
            try:
                key = _addr_key(b).lower()
                clip = next(o.read() for o in UnityPy.load(str(b)).objects if o.type.name == "AudioClip")
                dest = game / "audio" / "unity" / (_safe_slug(key) + ".ogg")
                dest.parent.mkdir(parents=True, exist_ok=True)
                proc = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", "pipe:0", "-c:a", "libvorbis",
                    "-q:a", str(cfg.export.get("audio_quality", 5)), str(dest)],
                    input=next(iter(clip.samples.values())), capture_output=True)
                if proc.returncode:
                    raise ValueError(proc.stderr.decode(errors="replace"))
                index[key] = dest.relative_to(game).as_posix()
            except Exception as exc:
                errors.append(f"{b.name}: {exc!r}")
        save_index("audio", index)
    if unlockables:
        textures("unlockables", "unlockables", "unlockables")
    if export_props:
        textures("characters", "props", "props")
    if export_bgs:
        textures("backgrounds", "backgrounds", "bgs")
    if resources:
        from .resources import export_resources
        extra, failures = export_resources(_find_data_dir(cfg.unity_game_dir), game, cfg)
        counts.update(extra)
        errors.extend(failures)
    if resources or export_props or export_bgs or export_audio:
        build_indices(data)
    return {"ok": not errors and any(counts.values()), "counts": counts, "errors": errors}


def build_indices(data):
    def load(name):
        path = data / f"unity_{name}_index.json"
        return json.loads(path.read_text("utf8")) if path.exists() else {}
    manifest = {"audio": load("audio")}
    for category, key in [("bgs", "bg"), ("props", "props")]:
        items = load(category)
        manifest[key] = {k:v["file"] for k,v in items.items()}
        manifest[category[:-1] + "_meta"] = items
    (data / "asset_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), "utf8")
    exact = {k+"|#ffffff":v for k,v in manifest["props"].items()}
    (data / "sprite_map.json").write_text(json.dumps(dict(exact=exact, by_actor={})), "utf8")

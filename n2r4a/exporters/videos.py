from __future__ import annotations
import logging
def print_log(message, **kwargs):
    logging.getLogger(__name__).debug(message)

import hashlib
import json
import re
import subprocess
from pathlib import Path


def _addr_key(bundle_path: Path) -> str:
    return re.sub(r"_[0-9a-f]{32}$", "", bundle_path.stem)


def _safe_slug(name: str) -> str:
    s = re.sub(r"[^0-9A-Za-z_]+", "_", name or "").strip("_").lower()
    h = hashlib.md5((name or "").encode("utf-8")).hexdigest()[:8]
    if not s:
        return f"v_{h}"
    if re.search(r"[^\x00-\x7f]", name or ""):
        return f"{s}_{h}"
    return s


def _probe_video(path: Path) -> tuple[int, int, str]:
    try:
        r = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "stream=codec_name,width,height",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
        if r.returncode or len(lines) < 3:
            raise ValueError(r.stderr or "No video stream")
        if len(lines) >= 3:
            return int(lines[1]), int(lines[2]), lines[0]
    except Exception as exc:
        import warnings as _warnings
        _warnings.warn(f"{path}: {exc!r}", RuntimeWarning)
        pass
    return 1920, 1080, "vp8"


def _infer_loop(actor_key: str, app_key: str) -> bool:
    low = f"{actor_key}|{app_key}".lower()
    if "noloop" in low:
        return False
    return True


def _infer_side_mask(w: int, h: int, actor_key: str, app_key: str) -> bool:
    # Unity side-by-side RGB + Alpha mask WebMs have exact 2x horizontal aspect (e.g. 3840x1080).
    if h > 0 and w >= h * 3:
        return True
    # Confession / full-frame loops that are 1920x1080 or 2560x1080 are opaque.
    return False


def export_videos(
    backgrounds_root: Path,
    video_out: Path,
    index_out: Path,
    force: bool = False,
) -> dict:
    import UnityPy

    video_out.mkdir(parents=True, exist_ok=True)
    index_out.parent.mkdir(parents=True, exist_ok=True)

    index: dict[str, dict] = {}
    exported = 0
    skipped = 0

    roots = [backgrounds_root] if backgrounds_root.exists() else []
    chars_root = backgrounds_root.parent / "characters"
    if chars_root.exists():
        roots.append(chars_root)

    for root in roots:
        for sub in sorted(root.iterdir()):
            if not sub.is_dir():
                continue
            actor_key = sub.name.lower()
            actor_slug = _safe_slug(actor_key)
            for b in sorted(sub.glob("*.bundle")):
                app_key = _addr_key(b).lower()
                try:
                    env = UnityPy.load(str(b))
                except Exception as exc:
                    import warnings as _warnings
                    _warnings.warn(f"{b}: {exc!r}", RuntimeWarning)
                    continue
                has_vc = any(o.type.name == "VideoClip" for o in env.objects)
                if not has_vc:
                    continue

                app_slug = _safe_slug(app_key)
                out_dir = video_out / actor_slug
                out_path = out_dir / f"{app_slug}.webm"
                rel = f"video/{actor_slug}/{app_slug}.webm"

                if not force and out_path.exists() and out_path.stat().st_size > 100:
                    w, h, codec = _probe_video(out_path)
                    side_mask = _infer_side_mask(w, h, actor_key, app_key)
                    disp_w = (w // 2) if side_mask else w
                    entry = {
                        "file": rel,
                        "side_mask": side_mask,
                        "loop": _infer_loop(actor_key, app_key),
                        "size": [disp_w, h],
                        "raw_size": [w, h],
                        "codec": codec,
                    }
                    index[f"{actor_key}|{app_key}"] = entry
                    skipped += 1
                    continue

                raw_bytes = None
                for f in env.files.values():
                    if hasattr(f, "files"):
                        for sub_n, sub_f in f.files.items():
                            if sub_n.endswith(".resource"):
                                raw_bytes = bytes(sub_f.bytes)
                                break
                    if raw_bytes is not None:
                        break

                if not raw_bytes:
                    print_log(f"[videos WARN] no .resource stream in {b.name}", flush=True)
                    continue

                out_dir.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(raw_bytes)
                w, h, codec = _probe_video(out_path)
                side_mask = _infer_side_mask(w, h, actor_key, app_key)
                disp_w = (w // 2) if side_mask else w
                entry = {
                    "file": rel,
                    "side_mask": side_mask,
                    "loop": _infer_loop(actor_key, app_key),
                    "size": [disp_w, h],
                    "raw_size": [w, h],
                    "codec": codec,
                }
                index[f"{actor_key}|{app_key}"] = entry
                exported += 1
                print_log(
                    f"[videos] {actor_key}|{app_key} -> {rel} "
                    f"({w}x{h} {codec} side_mask={side_mask} loop={entry['loop']})",
                    flush=True,
                )

    payload = {
        "generator": "portkit.videos",
        "count": len(index),
        "videos": dict(sorted(index.items())),
    }
    index_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print_log(f"[videos] total={len(index)} exported={exported} skipped={skipped} -> {index_out.name}", flush=True)
    return payload

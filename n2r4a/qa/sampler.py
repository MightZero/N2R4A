"""Automatic high-risk scene sampler for Agent-driven visual regression QA."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from n2r4a.config import ProjectConfig


def sample_high_risk_scenes(cfg: ProjectConfig, count: int = 15) -> dict[str, Any]:
    """Score events across all chapters and select diverse high-risk visual checkpoints."""
    events_dir = cfg.renpy_events_dir
    if not events_dir.exists():
        return {"ok": False, "error": f"Events directory not found: {events_dir}"}

    candidates: list[dict[str, Any]] = []
    for p in sorted(events_dir.glob("*.json")):
        script = p.stem
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        bg_scaled = False
        cam_active = False
        for ev_id, ev in data.items():
            cls = str(ev.get("cls") or "")
            params = ev.get("params") or {}
            line = int(ev.get("line") or 0)
            tags: list[str] = []
            score = 0

            if cls == "ModifyBackground":
                sc = params.get("Scale")
                pos = params.get("ScenePosition")
                if isinstance(sc, list) and sc and float(sc[0] or 1.0) != 1.0:
                    bg_scaled = True
                    tags.append("bg_scale")
                    score += 4
                if isinstance(pos, list) and len(pos) >= 2 and (pos[0] != 50.0 or pos[1] != 50.0):
                    tags.append("bg_offset")
                    score += 3
                at = params.get("AppearanceAndTransition")
                if isinstance(at, dict) and at.get("value") not in (None, "", "Crossfade"):
                    tags.append(f"transition:{at['value']}")
                    score += 3
            elif cls == "ModifyCamera":
                cam_active = bool(params.get("Zoom") or any(params.get("Offset") or []))
                if cam_active:
                    tags.append("camera_move")
                    score += 3
                if cam_active and bg_scaled:
                    tags.append("camera_plus_bg_scale")
                    score += 5
            elif cls == "ModifyCharacter":
                rot = params.get("Rotation")
                if isinstance(rot, list) and any(abs(float(x or 0.0)) > 1.0 for x in rot):
                    tags.append("char_rotation")
                    score += 4
                sc = params.get("Scale")
                if isinstance(sc, list) and sc and (float(sc[0] or 1.0) < 0.1 or float(sc[0] or 1.0) > 1.5):
                    tags.append("extreme_scale")
                    score += 4
            elif cls == "Spawn":
                tags.append(f"spawn:{params.get('Path')}")
                score += 4
            elif cls == "ShowUI":
                tags.append(f"ui:{params.get('UINames')}")
                score += 5

            if score >= 4:
                candidates.append({
                    "script": ev_id.split(":")[0],
                    "event_id": ev_id,
                    "line": line,
                    "cmd": cls,
                    "score": score,
                    "tags": tags,
                })

    # Greedy diversity selection across scripts and risk tags
    candidates.sort(key=lambda x: (-x["score"], x["script"], x["line"]))
    selected: list[dict[str, Any]] = []
    seen_scripts: dict[str, int] = {}
    seen_tags: set[str] = set()

    for c in candidates:
        if len(selected) >= count:
            break
        if seen_scripts.get(c["script"], 0) >= 2:
            continue
        novel = any(t not in seen_tags for t in c["tags"])
        if novel or len(selected) < count // 2:
            selected.append(c)
            seen_scripts[c["script"]] = seen_scripts.get(c["script"], 0) + 1
            seen_tags.update(c["tags"])

    for candidate in candidates:
        if len(selected) >= count:
            break
        if candidate not in selected:
            selected.append(candidate)
    return {
        "ok": bool(selected),
        "count": len(selected),
        "total_candidates": len(candidates),
        "samples": selected,
    }

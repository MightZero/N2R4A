"""Probe an original Unity / Naninovel build (read-only) to detect backend, layout, and assets."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from n2r4a.config import ProjectConfig


def _find_data_dir(game_dir: Path) -> Path | None:
    if not game_dir.exists():
        return None
    for child in sorted(game_dir.iterdir()):
        if child.is_dir() and child.name.endswith("_Data"):
            return child
    return None


def _detect_backend(game_dir: Path, data_dir: Path | None) -> str:
    if (game_dir / "GameAssembly.dll").exists():
        return "il2cpp"
    if data_dir and (data_dir / "il2cpp_data").exists():
        return "il2cpp"
    if data_dir and (data_dir / "Managed" / "Assembly-CSharp.dll").exists():
        return "mono"
    if (game_dir / "MonoBleedingEdge").exists():
        return "mono"
    return "unknown"


def _find_naninovel_aa_dir(data_dir: Path | None) -> Path | None:
    if not data_dir:
        return None
    aa_root = data_dir / "StreamingAssets" / "aa"
    if not aa_root.exists():
        return None
    for cand in aa_root.rglob("naninovel_assets_naninovel"):
        if cand.is_dir():
            return cand
    return aa_root


def probe_unity_project(cfg: ProjectConfig) -> dict[str, Any]:
    game_dir = cfg.unity_game_dir
    data_dir = _find_data_dir(game_dir)
    backend = _detect_backend(game_dir, data_dir)
    aa_dir = _find_naninovel_aa_dir(data_dir)

    categories: dict[str, int] = {}
    if aa_dir and aa_dir.exists():
        for sub in sorted(aa_dir.iterdir()):
            if sub.is_dir():
                categories[sub.name] = sum(1 for _ in sub.rglob("*.bundle"))

    exe_files = [p.name for p in sorted(game_dir.glob("*.exe")) if "UnityCrashHandler" not in p.name] if game_dir.exists() else []
    recommended_bridge = (
        "qa_bridge/il2cpp/N2R4A.QABridge.IL2CPP.csproj"
        if backend == "il2cpp"
        else ("qa_bridge/mono/N2R4A.QABridge.Mono.csproj" if backend == "mono" else None)
    )

    rm_present = bool(data_dir and ((data_dir / "globalgamemanagers").exists() or (data_dir / "data.unity3d").exists()) and (data_dir / "resources.assets").exists())
    if aa_dir and rm_present:
        asset_source = "addressables+resources"
    elif aa_dir:
        asset_source = "addressables"
    elif rm_present:
        asset_source = "resources"
    else:
        asset_source = "unknown"

    return {
        "ok": game_dir.exists() and data_dir is not None,
        "project_name": cfg.project_name,
        "unity_game_dir": str(game_dir),
        "data_dir": str(data_dir) if data_dir else None,
        "executables": exe_files,
        "runtime_backend": backend,
        "asset_source": asset_source,
        "resource_manager_present": rm_present,
        "recommended_qa_bridge": recommended_bridge,
        "addressables_dir": str(aa_dir) if aa_dir else None,
        "bundle_counts": categories,
        "total_bundles": sum(categories.values()),
    }

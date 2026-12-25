"""Configuration loader and runtime template synchronizer for N2R4A."""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


TOOLKIT_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_TEMPLATE_DIR = Path(__file__).parent / "runtime" / "game"
if not RUNTIME_TEMPLATE_DIR.exists():
    RUNTIME_TEMPLATE_DIR = TOOLKIT_ROOT / "runtime" / "game"


@dataclass
class QABridgeConfig:
    host: str = "127.0.0.1"
    port: int = 19876
    title_ui_patterns: list[str] = field(
        default_factory=lambda: ["TitleUI", "TitleBG", "TitleScreen", "TitleMenu", "CustomTitle"]
    )

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


@dataclass
class ProjectConfig:
    project_name: str
    unity_game_dir: Path
    unity_qa_dir: Path
    renpy_project_dir: Path
    renpy_sdk_dir: Path
    runtime_backend: str = "auto"
    design_resolution: tuple[int, int] = (1920, 1080)
    qa_bridge: QABridgeConfig = field(default_factory=QABridgeConfig)
    export: dict[str, Any] = field(default_factory=dict)
    actor_rules: dict[str, Any] = field(default_factory=dict)

    profile_dir: Path | None = None

    @property
    def renpy_game_dir(self) -> Path:
        return self.renpy_project_dir / "game"

    @property
    def renpy_data_dir(self) -> Path:
        return self.renpy_game_dir / "data"

    @property
    def renpy_events_dir(self) -> Path:
        return self.renpy_data_dir / "events"

    @property
    def renpy_story_dir(self) -> Path:
        return self.renpy_game_dir / "story"

    @property
    def renpy_appdata_dir(self) -> Path:
        return self.renpy_project_dir / "appdata"

    @classmethod
    def load(cls, path: str | Path) -> "ProjectConfig":
        p = Path(path).resolve()
        raw = json.loads(p.read_text(encoding="utf-8"))
        profile = (p.parent / raw["profile"]).resolve() if raw.get("profile") else None
        if profile:
            base = json.loads((profile / "profile.json").read_text("utf8"))
            for key in ("actor_rules", "export"):
                raw[key] = {**base.get(key, {}), **raw.get(key, {})}
        target = (p.parent / raw["renpy_project_dir"]).resolve()
        for key in ("unity_game_dir", "unity_qa_dir"):
            if raw.get(key) and target.is_relative_to((p.parent / raw[key]).resolve()):
                raise ValueError(f"Output overlaps {key}")
        qa_raw = raw.get("qa_bridge") or {}
        qa = QABridgeConfig(
            host=str(qa_raw.get("host", "127.0.0.1")),
            port=int(qa_raw.get("port", 19876)),
            title_ui_patterns=list(qa_raw.get("title_ui_patterns") or QABridgeConfig().title_ui_patterns),
        )
        res = raw.get("design_resolution") or [1920, 1080]
        return cls(
            profile_dir=profile,
            project_name=str(raw.get("project_name") or p.stem),
            unity_game_dir=(p.parent / raw["unity_game_dir"]).resolve(),
            unity_qa_dir=(p.parent / (raw.get("unity_qa_dir") or raw["unity_game_dir"])).resolve(),
            renpy_project_dir=(p.parent / raw["renpy_project_dir"]).resolve(),
            renpy_sdk_dir=(p.parent / raw["renpy_sdk_dir"]).resolve(),
            runtime_backend=str(raw.get("runtime_backend", "auto")).lower(),
            design_resolution=(int(res[0]), int(res[1])),
            qa_bridge=qa,
            export=dict(raw.get("export") or {}),
            actor_rules=dict(raw.get("actor_rules") or {}),
        )


def sync_runtime_template(cfg: ProjectConfig, overwrite_adapter: bool = False) -> dict[str, Any]:
    """Copy purified N2R4A engine modules into target Ren'Py project without clobbering game adapters."""
    target_game = cfg.renpy_game_dir
    copied: list[str] = []
    skipped: list[str] = []

    for sub in ("engine", "adapter", "data", "story", "images", "audio", "video"):
        (target_game / sub).mkdir(parents=True, exist_ok=True)

    for rel, source in cfg.export.get("support_files", {}).items():
        src = (cfg.unity_game_dir / source).resolve()
        dst = (target_game / rel).resolve()
        if not src.is_relative_to(cfg.unity_game_dir.resolve()) or not dst.is_relative_to(target_game.resolve()):
            raise ValueError(f"Support file outside project: {rel}")
        if dst.exists() and not overwrite_adapter:
            skipped.append(rel)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(rel)
    if "printer_manifest" in cfg.export:
        path = target_game / "data/printer_manifest.json"
        if not path.exists() or overwrite_adapter:
            path.write_text(json.dumps(cfg.export["printer_manifest"], ensure_ascii=False), "utf8")
            copied.append("data/printer_manifest.json")
        else:
            skipped.append("data/printer_manifest.json")

    # Always sync generic engine modules and debug_bridge.rpy
    if not (RUNTIME_TEMPLATE_DIR / "engine/nani_core.rpy").is_file():
        raise FileNotFoundError(RUNTIME_TEMPLATE_DIR)
    for src in sorted((RUNTIME_TEMPLATE_DIR / "engine").glob("*.rpy")):
        dst = target_game / "engine" / src.name
        shutil.copy2(src, dst)
        copied.append(str(dst.relative_to(target_game)))

    if cfg.profile_dir:
        for src in sorted((cfg.profile_dir / "adapter").glob("*.rpy")):
            dst = target_game / "adapter" / src.name
            if dst.exists() and not overwrite_adapter:
                skipped.append(str(dst.relative_to(target_game)))
            else:
                shutil.copy2(src, dst)
                copied.append(str(dst.relative_to(target_game)))
    if not (target_game / "screens.rpy").exists():
        shutil.copy2(RUNTIME_TEMPLATE_DIR / "nani_screens.rpy", target_game / "nani_screens.rpy")
        copied.append("nani_screens.rpy")
    if not (target_game / "options.rpy").exists():
        w, h = cfg.design_resolution
        (target_game / "nani_options.rpy").write_text(
            f"define config.screen_width = {w}\ndefine config.screen_height = {h}\n", "utf8")
        copied.append("nani_options.rpy")
    font = cfg.export.get("sdk_font")
    if font:
        if Path(font).name != font:
            raise ValueError("sdk_font must be a filename")
        font_dir = target_game / "fonts"
        font_dir.mkdir(exist_ok=True)
        shutil.copy2(cfg.renpy_sdk_dir / "sdk-fonts" / font, font_dir / font)
        (target_game / "nani_font.rpy").write_text(f"style default:\n    font 'fonts/{font}'\n", "utf8")
        copied.extend(["nani_font.rpy", "fonts/" + font])
    dbg_src = RUNTIME_TEMPLATE_DIR / "debug_bridge.rpy"
    if dbg_src.exists():
        dst = target_game / "debug_bridge.rpy"
        shutil.copy2(dbg_src, dst)
        copied.append("debug_bridge.rpy")

    # Never clobber existing game_adapter.rpy or actor_rules.json unless explicitly requested
    for rel in ("adapter/game_adapter.rpy", "data/actor_rules.json"):
        src = RUNTIME_TEMPLATE_DIR / rel
        dst = target_game / rel
        if dst.exists() and not overwrite_adapter:
            skipped.append(rel)
        elif src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(rel)

    # Merge actor_rules overrides from project.json if provided
    if cfg.actor_rules or cfg.design_resolution != (1920, 1080):
        rules_path = target_game / "data" / "actor_rules.json"
        existing = json.loads(rules_path.read_text(encoding="utf-8")) if rules_path.exists() else {}
        if "data/actor_rules.json" not in skipped:
            existing["default_char_y"] = cfg.design_resolution[1]
            existing["wide_bg_half_width"] = cfg.design_resolution[0] / 2
        existing.update(cfg.actor_rules)
        rules_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "renpy_game_dir": str(target_game),
        "copied": copied,
        "skipped": skipped,
    }

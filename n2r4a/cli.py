"""Unified Agent-first CLI for N2R4A (Naninovel to Renpy for Agent Toolkit)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from n2r4a import __version__
from n2r4a.audit import audit_project, run_renpy_lint, scan_engine_gaps
from n2r4a.config import ProjectConfig, sync_runtime_template
from n2r4a.exporters import export_assets
from n2r4a.probe import probe_unity_project
from n2r4a.qa import (
    UnityQABridgeClient,
    compare_images,
    compare_states,
    generate_markdown_report,
    sample_high_risk_scenes,
)
from n2r4a.transpiler import emit_story_scripts


def _emit(payload: dict[str, Any], as_json: bool) -> int:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for k, v in payload.items():
            print(f"{k}: {v}")
    return 0 if payload.get("ok", False) else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="n2r4a",
        description="Naninovel to Renpy for Agent Toolkit (N2R4A)",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def add_common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--config", required=True, help="Path to project.json")
        sp.add_argument("--json", dest="as_json", action="store_true", help="Emit machine-readable JSON")

    sp_init = sub.add_parser("init", help="Sync purified N2R4A Ren'Py runtime template into target project")
    add_common(sp_init)
    sp_init.add_argument("--overwrite-adapter", action="store_true", help="Overwrite existing game_adapter.rpy")

    sp_probe = sub.add_parser("probe", help="Inspect Unity/Naninovel build (IL2CPP/Mono, bundles, layout)")
    add_common(sp_probe)

    sp_export = sub.add_parser("export", help="Export Unity Addressables assets and build JSON indices")
    add_common(sp_export)
    sp_export.add_argument("--all", action="store_true", help="Export scripts and all supported asset categories")
    sp_export.add_argument("--props", action="store_true")
    sp_export.add_argument("--bgs", action="store_true")
    sp_export.add_argument("--audio", action="store_true")

    for category in ("scripts", "layers", "printers", "videos", "resources", "unlockables"):
        sp_export.add_argument("--" + category, action="store_true")

    sp_port = sub.add_parser("port", help="Transpile data/events/*.json into thin story/pk_*.rpy scripts")
    add_common(sp_port)
    sp_port.add_argument("--scripts", help="Comma-separated script names for vertical-slice porting (e.g. Chapter1,Chapter2)")

    sp_audit = sub.add_parser("audit", help="Run full-route static audit or engine gap scan")
    add_common(sp_audit)
    sp_audit.add_argument("--strict", action="store_true", help="Exit unsuccessfully for warnings as well as errors")
    sp_audit.add_argument("--gaps", action="store_true", help="Scan events/*.json for unsupported commands & custom UIs")

    sp_lint = sub.add_parser("lint", help="Run Ren'Py lint with isolated APPDATA")
    add_common(sp_lint)

    sp_qa = sub.add_parser("qa", help="Dual-engine visual & state QA commands")
    qa_sub = sp_qa.add_subparsers(dest="qa_cmd", required=True)

    qa_health = qa_sub.add_parser("health", help="Check Unity QA Bridge /health endpoint")
    add_common(qa_health)

    qa_sample = qa_sub.add_parser("sample", help="Auto-select high-risk visual regression checkpoints")
    add_common(qa_sample)
    qa_sample.add_argument("--count", type=int, default=15)
    qa_sample.add_argument("--out", help="Optional path to save sample plan JSON")

    qa_diff = qa_sub.add_parser("diff", help="Capture Unity frame/state or diff Unity vs Ren'Py outputs")
    add_common(qa_diff)
    qa_diff.add_argument("--script", required=True, help="Naninovel script name")
    qa_diff.add_argument("--line", type=int, required=True, help="Target script line index")
    qa_diff.add_argument("--from-line", type=int, default=0, help="Start line for Unity fast-forward and RenPy replay (0 uses automatic replay context)")
    qa_diff.add_argument("--waiting-dialogue", action="store_true",
                         help="Compare the preceding PrintText when the Unity input wait points to the next command")
    qa_diff.add_argument("--event", help="Replay this event on Ren'Py using SDK test, e.g. E0012")
    qa_diff.add_argument("--unity-png", help="Use a saved Unity capture without contacting the live bridge")
    qa_diff.add_argument("--unity-state", help="Matching saved Unity state JSON")
    qa_diff.add_argument("--renpy-png", help="Existing Ren'Py screenshot PNG to diff against Unity")
    qa_diff.add_argument("--renpy-state", help="Existing Ren'Py state JSON to diff against Unity")
    qa_diff.add_argument("--out", default="qa_out", help="Output directory")

    qa_report = qa_sub.add_parser("report", help="Generate Markdown QA summary report")
    add_common(qa_report)
    qa_report.add_argument("--input", required=True, help="Directory containing per-scene QA results")
    qa_report.add_argument("--out", required=True, help="Output Markdown report path")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return dispatch(args)
    except Exception as exc:
        return _emit({"ok": False, "error": str(exc), "type": type(exc).__name__}, args.as_json)


def dispatch(args):
    cfg = ProjectConfig.load(args.config)

    if args.command == "init":
        return _emit(sync_runtime_template(cfg, overwrite_adapter=args.overwrite_adapter), args.as_json)

    if args.command == "probe":
        return _emit(probe_unity_project(cfg), args.as_json)

    if args.command == "export":
        do_all = args.all or not (args.props or args.bgs or args.audio or args.layers or args.scripts or args.printers or args.videos or args.resources or args.unlockables)
        res = export_assets(
            cfg,
            export_props=do_all or args.props,
            export_bgs=do_all or args.bgs,
            export_audio=do_all or args.audio,
            scripts=do_all or args.scripts, layers=do_all or args.layers,
            printers=do_all or args.printers, videos=do_all or args.videos, resources=do_all or args.resources,
            unlockables=do_all or args.unlockables,
        )
        return _emit(res, args.as_json)

    if args.command == "port":
        only = [s.strip() for s in args.scripts.split(",") if s.strip()] if getattr(args, "scripts", None) else None
        return _emit(emit_story_scripts(cfg, only_scripts=only), args.as_json)

    if args.command == "audit":
        res = scan_engine_gaps(cfg) if args.gaps else audit_project(cfg)
        if args.strict:
            res["ok"] = res["clean"]
        return _emit(res, args.as_json)

    if args.command == "lint":
        return _emit(run_renpy_lint(cfg), args.as_json)

    if args.command == "qa":
        if args.qa_cmd == "health":
            try:
                res = UnityQABridgeClient(cfg.qa_bridge).health()
            except Exception as exc:
                res = {"ok": False, "error": str(exc)}
            return _emit(res, args.as_json)

        if args.qa_cmd == "sample":
            res = sample_high_risk_scenes(cfg, count=args.count)
            if args.out and res.get("ok"):
                out_p = Path(args.out)
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            return _emit(res, args.as_json)

        if args.qa_cmd == "diff":
            from .transpiler.flow import safe_ident
            from .qa.capture import capture
            out_dir = Path(args.out) / f"{safe_ident(args.script)}_L{args.line}"
            out_dir.mkdir(parents=True, exist_ok=True)
            if args.unity_png or args.unity_state:
                if not args.unity_png or not args.unity_state:
                    raise ValueError("Provide both --unity-png and --unity-state")
                u_png = Path(args.unity_png)
                u_state = json.loads(Path(args.unity_state).read_text("utf-8"))
                player = u_state.get("player") or {}
                if player.get("script") != args.script or player.get("lineIndex") != args.line:
                    raise ValueError(f"Unity capture mismatch: {player}")
                if not u_png.is_file():
                    raise FileNotFoundError(u_png)
            else:
                client = UnityQABridgeClient(cfg.qa_bridge)
                u_state = client.advance_to_line(args.script, args.line, from_line=args.from_line)
                u_png = client.screenshot(out_dir / "unity.png")
                after = client.state().get("player") or {}
                if any(after.get(k) != u_state["player"].get(k) for k in ("script","lineIndex","index","waitingForInput")):
                    raise RuntimeError("Unity advanced while capturing the screenshot")
            if args.event:
                eid = args.script + ":" + args.event
                events = json.loads((cfg.renpy_events_dir / (safe_ident(args.script) + ".json")).read_text("utf8"))
                if events.get(eid, {}).get("line") != args.line:
                    raise ValueError(f"{eid} does not correspond to line {args.line}")
                player = u_state.get("player") or {}
                index = player.get("index")
                if isinstance(index, int) and int(args.event[1:]) != index:
                    raise ValueError(f"Unity player index {index} does not match {eid}")
                if args.waiting_dialogue:
                    if not player.get("waitingForInput") or not isinstance(index, int):
                        raise ValueError("No Unity input wait at this event")
                    previous = f"{args.script}:E{index - 1:04d}"
                    if events.get(previous, {}).get("cls") != "PrintText":
                        raise ValueError(f"Previous event {previous} is not dialogue")
                    eid = previous
                args.renpy_png, args.renpy_state = capture(cfg, args.script, eid, out_dir, args.from_line)
            (out_dir / "unity_state.json").write_text(json.dumps(u_state, ensure_ascii=False, indent=2), encoding="utf-8")
            res: dict[str, Any] = {"ok": True, "unity_png": str(u_png), "unity_state": str(out_dir / "unity_state.json")}
            if args.event:
                res["replayed_event"] = eid
            res["mode"] = "compare" if args.renpy_png or args.renpy_state else "capture_only"
            if args.renpy_png:
                res["visual_metrics"] = compare_images(u_png, Path(args.renpy_png), out_dir, label=f"{args.script}:L{args.line}")
            if args.renpy_state:
                r_state = json.loads(Path(args.renpy_state).read_text(encoding="utf-8"))
                sd = compare_states(u_state, r_state)
                (out_dir / "state_diff.json").write_text(json.dumps(sd, ensure_ascii=False, indent=2), encoding="utf-8")
                res["state_diff"] = sd
            return _emit(res, args.as_json)

        if args.qa_cmd == "report":
            res = generate_markdown_report(Path(args.input), Path(args.out))
            return _emit(res, args.as_json)

    return 1


if __name__ == "__main__":
    sys.exit(main())

"""Static route auditor, engine gap scanner, and Windows-safe Ren'Py lint runner."""
from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from n2r4a.config import ProjectConfig

from ..transpiler.compiler import SUPPORTED_ENGINE_COMMANDS
from .validation import event_tables, handler_coverage, read_object

BUILTIN_KNOWN_UI = {"PauseUI", "TitleUI", "LoadingUI"}


def scan_engine_gaps(cfg: ProjectConfig) -> dict[str, Any]:
    """Scan all exported events/*.json for unsupported commands, custom UIs, and transitions."""
    events_dir = cfg.renpy_events_dir
    cmd_counts: Counter[str] = Counter()
    ui_counts: Counter[str] = Counter()
    transition_counts: Counter[str] = Counter()
    spawn_counts: Counter[str] = Counter()
    files_scanned = 0

    problems, warnings = [], []
    for path, events in event_tables(cfg, problems, warnings):
        files_scanned += 1
        for ev in events.values():
            cls = str(ev.get("cls") or ev.get("cmd") or "")
            params = ev.get("params") or {}
            if cls:
                cmd_counts[cls] += 1
            if cls in ("ShowUI", "HideUI"):
                names = params.get("UINames") or []
                if isinstance(names, str):
                    names = [names]
                for nm in names:
                    if nm:
                        ui_counts[str(nm)] += 1
            if cls == "Spawn" and params.get("Path"):
                spawn_counts[str(params["Path"])] += 1
            at = params.get("AppearanceAndTransition")
            if isinstance(at, dict) and at.get("value"):
                transition_counts[str(at["value"])] += 1
            if params.get("Transition"):
                transition_counts[str(params["Transition"])] += 1
    adapters = "\n".join(p.read_text("utf8") for p in (cfg.renpy_game_dir / "adapter").rglob("*.rpy"))
    commands = set(re.findall(r'^\s*nani_register(?:_custom_cmd)?\(["\x27](\w+)', adapters, re.M))
    uis = set(re.findall(r'^\s*nani_register_ui_handler\(["\x27](\w+)', adapters, re.M))
    unsupported_cmds = {k: v for k, v in sorted(cmd_counts.items()) if k not in SUPPORTED_ENGINE_COMMANDS | commands}
    custom_uis = {k: v for k, v in sorted(ui_counts.items()) if k not in BUILTIN_KNOWN_UI | uis}

    if not cmd_counts:
        problems.append("No commands to audit")
    coverage = handler_coverage(cfg,cmd_counts,warnings)
    for name, counts in (("unsupported command",unsupported_cmds),("custom UI",custom_uis)):
        warnings.extend(f"{name}: {key!r} ({n})" for key,n in counts.items())
    for field, values in (("transition",transition_counts),("spawn",spawn_counts)):
        warnings.extend(f"{field} {k!r} ({n}) requires visual verification" for k,n in values.items())
    return {
        "ok": not problems and not unsupported_cmds and not custom_uis,
        "clean": not problems and not warnings,
        "problems": problems, "warnings": warnings, "coverage": coverage,
        "events_files_scanned": files_scanned,
        "total_events": sum(cmd_counts.values()),
        "unsupported_commands": unsupported_cmds,
        "custom_uis": custom_uis,
        "spawn_fx": dict(spawn_counts.most_common()),
        "transitions": dict(transition_counts.most_common()),
    }


def audit_project(cfg: ProjectConfig) -> dict[str, Any]:
    """Static full-route audit across all story/*.rpy: jumps, declared defaults, and interpolation typos."""
    game_dir = cfg.renpy_game_dir
    story_dir = cfg.renpy_story_dir

    declared_vars: set[str] = set()
    defined_labels: set[str] = set()
    jumps: list[tuple[str, int, str]] = []
    interpolations: list[tuple[str, int, str]] = []

    re_default = re.compile(r"^\s*(?:default|define)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=")
    re_label = re.compile(r"^\s*label\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(|:)")
    re_jump = re.compile(r"^\s*(?:jump|call)\s+([A-Za-z_][A-Za-z0-9_]*)\b")
    re_interp = re.compile(r"\[([A-Za-z_][A-Za-z0-9_]*)\]")

    rpy_files = list(game_dir.rglob("*.rpy"))
    problems = []
    warnings = []
    log_path = cfg.renpy_project_dir / "log.txt"
    if log_path.is_file():
        for number, message in enumerate(log_path.read_text("utf8",errors="replace").splitlines(),1):
            if "[NANI_WARN]" in message or "failed to load" in message.lower() or "Traceback (most recent call last)" in message:
                warnings.append(f"log.txt:{number}: {message}")
    diagnostics = cfg.renpy_data_dir / "export_diagnostics.json"
    if diagnostics.exists():
        report = read_object(diagnostics, problems)
        if not report.get("ok"):
            problems.append("Latest export failed or incomplete")
        for key,target in (("errors",problems),("warnings",warnings)):
            for message in report.get(key, []):
                target.append(f"Export: {message}")
    gaps = scan_engine_gaps(cfg)
    problems.extend(gaps["problems"])
    warnings.extend(gaps["warnings"])
    if cfg.unity_qa_dir == cfg.unity_game_dir:
        warnings.append("Unity QA directory is the original game")
    for script in cfg.export.get("skip_scripts", []):
        warnings.append(f"Excluded script: {script}")
    for script in cfg.export.get("return_scripts", []):
        warnings.append(f"Return stub: {script}")
    for path in (game_dir / "adapter").glob("*.rpy"):
        src = path.read_text("utf8")
        for fn in re.findall(r"(?m)^ +def (\w+)\([^\n]*\):\s*\n +(?:return True|pass)\s*$", src):
            warnings.append(f"{path.name}: placeholder handler {fn}")
        if re.search(r"nani_register(?:_ui_handler|_custom_cmd)\(\w+", src):
            warnings.append(f"{path.name}: dynamic registration requires runtime check")
    for path in rpy_files:
        for hit in re.finditer(r"(?m)^ +except[^\n]*:\s*\n +pass\b", path.read_text("utf8")):
            warnings.append(f"{path.relative_to(game_dir)}:{path.read_text('utf8').count(chr(10),0,hit.start())+1}: exception swallowed")
    if not any("screen nani_title(" in path.read_text("utf8") for path in rpy_files):
        warnings.append("No title adapter detected, verify host main menu")
    event_ids = set()
    for table,events in event_tables(cfg, problems, warnings):
        chars = []
        inferred = []
        for eid, event in events.items():
            if eid in event_ids:
                problems.append(f"Duplicate event {eid}")
            event_ids.add(eid)
            params = event.get("params") or {}
            if event.get("source") == "heuristic":
                inferred.append(eid)
            if "_raw" in params:
                warnings.append(f"{eid}: raw arguments for {event['cls']}")
            if event.get("cls") == "ModifyCharacter":
                chars.append(params)
                if not ((params.get("IdAndAppearance") or {}).get("name") or params.get("Id")):
                    warnings.append(f"{eid}: no actor identity")
            if event.get("cls") in ("ShowUI", "HideUI") and not any(str(n).strip() for n in params.get("UINames", [])):
                warnings.append(f"{eid}: empty UI identifier")
        if inferred:
            warnings.append(f"{table.stem}: {len(inferred)} heuristic events, see event source fields")
        if chars:
            for fields in (("Position", "ScenePosition"), ("Visible",), ("Scale",)):
                if not any(any(k in p for k in fields) for p in chars):
                    warnings.append(f"{table.stem}: no {'/'.join(fields)} in {len(chars)} character commands")
    manifest = cfg.renpy_data_dir / "scripts.json"
    if not manifest.exists():
        warnings.append("Missing script manifest")
    else:
        index = read_object(manifest,problems)
        for orphan in sorted({p.stem for p in cfg.renpy_events_dir.glob("*.json")} - set(index)):
            warnings.append(f"{orphan}: event table not declared in manifest")
        for key, row in index.items():
            if not isinstance(row,dict) or not isinstance(row.get("warnings",[]),list):
                problems.append(f"Malformed script manifest entry {key}")
                continue
            warnings.extend(f"{key}: {w}" for w in row.get("warnings", []))
            if not any(e.startswith(str(row.get("id",key)) + ":") for e in event_ids):
                warnings.append(f"{key}: no events")
    for rel in cfg.export.get("support_files",{}):
        if not (game_dir / rel).is_file():
            problems.append(f"Missing profile file {rel}")
    for name in ("actor_rules", "character_metadata", "sprite_map", "asset_manifest"):
        path = cfg.renpy_data_dir / (name + ".json")
        if path.exists():
            read_object(path,problems)
    for name in ("bgs", "props", "audio", "videos", "unlockables"):
        path = cfg.renpy_data_dir / f"unity_{name}_index.json"
        if not path.exists() or not read_object(path,problems):
            warnings.append(f"Missing or empty index: {path.name}")
    assets = set()
    data = cfg.renpy_data_dir
    def record_files(obj):
        if isinstance(obj, dict):
            if isinstance(obj.get("file"), str):
                assets.add(obj["file"])
            for value in obj.values():
                record_files(value)
        elif isinstance(obj, list):
            for value in obj:
                record_files(value)
    for path in [*data.glob("unity_*_index.json"), *data.glob("printer_manifest.json"), *(data / "layers").glob("*.json")]:
        obj = read_object(path,problems)
        if path.name == "unity_audio_index.json":
            for key,value in obj.items():
                if isinstance(value,str):
                    assets.add(value)
                else:
                    problems.append(f"{path.name}: invalid audio entry {key}")
        else:
            record_files(obj)
    for rel in assets:
        if not (game_dir / rel).resolve().is_relative_to(game_dir.resolve()):
            problems.append(f"Asset outside game directory: {rel}")
    missing_assets = sorted(rel for rel in assets if not (game_dir / rel).is_file())
    problems.extend(f"Missing asset {rel}" for rel in missing_assets)
    if not any(story_dir.glob("pk_*.rpy")) or not event_ids:
        problems.append("Missing story or events")
    for p in sorted(rpy_files):
        rel = str(p.relative_to(game_dir))
        for lineno, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            m = re_default.match(line)
            if m:
                declared_vars.add(m.group(1))
            ml = re_label.match(line)
            if ml:
                if ml.group(1) in defined_labels:
                    problems.append(f"Duplicate label {ml.group(1)}")
                defined_labels.add(ml.group(1))
            if rel.startswith("story"):
                if "# unresolved goto" in line or "# choice parse error" in line or "# TODO set:" in line:
                    problems.append(f"{rel}:{lineno}: incomplete flow")
                if line.lstrip().startswith("$ "):
                    try:
                        compile(line.strip()[2:], rel, "exec")
                    except SyntaxError as exc:
                        problems.append(f"{rel}:{lineno}: {exc.msg}")
                    for eid in re.findall(r'nani(?:_say)?\("([^"]+:E\d+)"', line):
                        if eid not in event_ids:
                            problems.append(f"{rel}:{lineno}: missing event {eid}")
                mj = re_jump.match(line)
                if mj and mj.group(1) not in ("expression", "screen"):
                    jumps.append((rel, lineno, mj.group(1)))
                if '"' in line and not line.lstrip().startswith("#"):
                    for mi in re_interp.finditer(line):
                        interpolations.append((rel, lineno, mi.group(1)))

    unresolved_jumps = [
        {"file": f, "line": ln, "target": tgt}
        for f, ln, tgt in jumps
        if tgt not in defined_labels
    ]

    lower_map = {v.lower(): v for v in declared_vars}
    case_mismatches = []
    undeclared_interps = []
    for f, ln, var in interpolations:
        if var in declared_vars:
            continue
        if var.lower() in lower_map:
            case_mismatches.append({"file": f, "line": ln, "used": var, "expected": lower_map[var.lower()]})
        else:
            undeclared_interps.append({"file": f, "line": ln, "var": var})

    if "start" not in defined_labels or not any(x.startswith("pk_") for x in defined_labels):
        problems.append("No start or chapter label")
    for rel in ("errors.txt","traceback.txt"):
        path = cfg.renpy_project_dir / rel
        if path.exists() and path.stat().st_size:
            warnings.append(f"{rel} exists, verify its timestamp against the latest run")
    warnings = list(dict.fromkeys(warnings))
    problems = list(dict.fromkeys(problems))
    errors = len(problems) + len(unresolved_jumps) + len(case_mismatches) + len(undeclared_interps)
    return {
        "ok": errors == 0,
        "errors": errors, "problems": problems, "warnings": warnings, "coverage": gaps["coverage"],
        "clean": errors == 0 and not warnings, "warning_count": len(warnings),
        "files_scanned": len(rpy_files), "assets_checked": len(assets), "missing_assets": missing_assets,
        "labels_defined": len(defined_labels),
        "jumps_checked": len(jumps),
        "unresolved_jumps": unresolved_jumps,
        "case_mismatches": case_mismatches,
        "undeclared_interpolations": undeclared_interps,
    }


def run_renpy_lint(cfg: ProjectConfig) -> dict[str, Any]:
    """Run Ren'Py lint with isolated APPDATA so Windows never silently skips linting."""
    renpy_exe = cfg.renpy_sdk_dir / ("renpy.exe" if os.name == "nt" else "renpy.sh")
    if not renpy_exe.exists():
        return {"ok": False, "clean": False, "error": f"Ren'Py executable not found: {renpy_exe}"}

    appdata = cfg.renpy_appdata_dir
    appdata.mkdir(parents=True, exist_ok=True)
    errors_txt = cfg.renpy_project_dir / "errors.txt"
    before = errors_txt.stat().st_mtime_ns if errors_txt.exists() else None

    env = dict(os.environ)
    env["APPDATA"] = str(appdata)

    sdk_python = cfg.renpy_sdk_dir / "lib/py3-windows-x86_64/python.exe"
    launcher = cfg.renpy_sdk_dir / "renpy.py"
    command = [str(renpy_exe)]
    if os.name == "nt" and sdk_python.exists() and launcher.exists():
        command = [str(sdk_python), "-E", str(launcher)]
    proc = subprocess.run(
        command + [str(cfg.renpy_project_dir), "lint", "--error-code"],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    err_content = errors_txt.read_text(encoding="utf-8", errors="replace") if errors_txt.exists() and errors_txt.stat().st_mtime_ns != before else ""
    clean = proc.returncode == 0 and not err_content.strip() and "lint report" in proc.stdout and "Traceback" not in proc.stderr
    return {
        "ok": clean,
        "clean": clean,
        "script_lint_ok": proc.returncode == 0 and "lint report" in proc.stdout and not err_content.strip(),
        "cache_write_errors": sum("PermissionError" in line and ".rpyc" in line for line in proc.stderr.splitlines()),
        "returncode": proc.returncode,
        "errors_txt": err_content,
        "stdout_head": "\n".join(proc.stdout.splitlines()[:16]),
        "stdout_tail": "\n".join(proc.stdout.splitlines()[-30:]),
        "stderr_tail": "\n".join(proc.stderr.splitlines()[-20:]),
    }

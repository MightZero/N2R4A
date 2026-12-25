"""Replay visual events only, using a temporary Ren'Py testcase."""
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile

from ..transpiler.flow import safe_ident


def capture(cfg, script, event_id, out, from_line=0):
    table = json.loads((cfg.renpy_events_dir / (safe_ident(script) + ".json")).read_text("utf8"))
    if event_id not in table or not event_id.startswith(script + ":E"):
        raise ValueError(f"No event {event_id}")
    if not 0 <= from_line <= table[event_id]["line"]:
        raise ValueError("Replay start must precede or match the displayed event")
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    appdata = cfg.renpy_appdata_dir
    appdata.mkdir(parents=True, exist_ok=True)
    exe = cfg.renpy_sdk_dir / ("renpy.exe" if os.name == "nt" else "renpy.sh")
    with tempfile.TemporaryDirectory(dir=out) as staging:
        stem = Path(staging) / "renpy"
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=cfg.renpy_game_dir,
                                         prefix="n2r4a_check_", suffix=".rpy", delete=False) as f:
            f.write(f'''
label n2r4a_check_frame:
    scene bg black
    $ n2r4a_replay_frame({event_id!r}, {from_line!r})
    $ renpy.pause(0.8, hard=True)
    python:
        import base64
        frame = renpy.screenshot_to_bytes((config.screen_width, config.screen_height))
        print("N2R4A_PNG=" + base64.b64encode(frame).decode("ascii"), flush=True)
        print("N2R4A_STATE=" + _qa_json.dumps(n2r4a_export_live_state(), ensure_ascii=True, default=str), flush=True)
        renpy.quit()

testcase n2r4a_frame:
    run Jump("n2r4a_check_frame")
    pause 3
''')
        env = {**os.environ, "APPDATA": str(appdata), "RENPY_DISABLE_SOUND": "1"}
        if os.environ.get("N2R4A_HEADLESS") == "1":
            env.update(SDL_VIDEODRIVER="dummy", RENPY_RENDERER="sw")
        try:
            proc = subprocess.run([str(exe), str(cfg.renpy_project_dir), "--savedir", staging, "test", "n2r4a_frame"],
                                  env=env,
                                  capture_output=True, timeout=90)
            for line in proc.stdout.splitlines():
                if line.startswith(b"N2R4A_PNG="):
                    stem.with_suffix(".png").write_bytes(base64.b64decode(line.split(b"=", 1)[1]))
                elif line.startswith(b"N2R4A_STATE="):
                    stem.with_suffix(".json").write_bytes(line.split(b"=", 1)[1])
            if proc.returncode or not all(stem.with_suffix(x).exists() for x in (".png", ".json")):
                raise RuntimeError(f"SDK exit {proc.returncode}: " + proc.stdout.decode("utf8", "replace")[-1500:] + proc.stderr.decode("utf8", "replace")[-350:])
            for ext in (".png", ".json"):
                stem.with_suffix(ext).replace(out / ("renpy" + ext))
        finally:
            Path(f.name).unlink(missing_ok=True)
            Path(f.name + "c").unlink(missing_ok=True)
    return out / "renpy.png", out / "renpy.json"

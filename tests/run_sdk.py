"""Run only on a disposable generated project. Ren'Py also writes game/saves."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from n2r4a.config import ProjectConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test", choices=["route", "roundtrip", "screens", "navigation"])
    parser.add_argument("--config", required=True)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    cfg = ProjectConfig.load(args.config)
    game = cfg.renpy_project_dir
    if args.test == "roundtrip" and not all(os.getenv(k) for k in ("N2_FLAGS", "N2_FRAME")):
        parser.error("roundtrip requires N2_FLAGS and N2_FRAME")
    target = cfg.renpy_game_dir / "n2_validation.rpy"
    compiled = target.with_suffix(".rpyc")
    if compiled.exists():
        raise FileExistsError(compiled)
    source_dir = cfg.profile_dir if args.test == "navigation" else Path(__file__).parent
    source = (source_dir / (args.test + ".rpy")).read_bytes()
    savedir = game / "test-saves"
    savedir.mkdir(exist_ok=True)
    exe = cfg.renpy_sdk_dir / ("renpy.exe" if os.name == "nt" else "renpy.sh")
    env = dict(os.environ, APPDATA=str(cfg.renpy_appdata_dir), RENPY_DISABLE_SOUND="1",
               SDL_VIDEODRIVER="dummy", RENPY_RENDERER="sw", RENPY_TEST_READONLY_COMMON="1")
    if args.test != "navigation":
        env["RENPY_SKIP_MAIN_MENU"] = "1"
    if args.test in ("screens", "navigation"):
        env.pop("SDL_VIDEODRIVER")
        env.pop("RENPY_RENDERER")
    output = game / (args.test + ".out")
    with target.open("xb") as script:
        script.write(source)
    try:
        with output.open("wb") as log:
            proc = subprocess.run([str(exe), str(game), "--savedir", str(savedir), "test", "n2_check"],
                                  env=env, stdout=log, stderr=subprocess.STDOUT, timeout=args.timeout)
        data = output.read_text("utf8", errors="replace")
        markers = ("N2_DONE ",) if args.test != "roundtrip" else (
            "N2_OK save ", "N2_OK rollback ", "N2_OK after_load_callback ", "N2_OK load ")
        print(data[-2300:])
        if proc.returncode or not all(marker in data for marker in markers):
            raise SystemExit(f"SDK validation failed, see {output}")
    finally:
        target.unlink(missing_ok=True)
        compiled.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

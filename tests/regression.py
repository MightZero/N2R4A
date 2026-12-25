"""Run profile-specific checks in disposable projects, keeping each SDK log."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from n2r4a.config import ProjectConfig


def check(config, case, out):
    cfg = ProjectConfig.load(config)
    test = case["test"]
    tag = case.get("tag", test)
    if Path(tag).name != tag:
        raise ValueError(tag)
    env = {k:v for k,v in os.environ.items() if not k.startswith("N2_")}
    env["N2_AUDIO"] = "1"
    for key in ("entry","index","flags","answers","frame","prefer","persistent"):
        if key in case:
            v = case[key]
            env["N2_"+key.upper()] = v if isinstance(v,str) else json.dumps(v,ensure_ascii=False)
    proc = subprocess.run([sys.executable,"-X","utf8",str(Path(__file__).with_name("run_sdk.py")),
                           test,"--config",config,"--timeout","90"],env=env,capture_output=True)
    log = cfg.renpy_project_dir / (test+".out")
    if log.exists():
        shutil.copy2(log,out/(tag+".log"))
    if proc.returncode:
        raise RuntimeError((proc.stdout+proc.stderr).decode("utf8","replace")[-1200:])
    text = log.read_text("utf8",errors="replace")
    runtime_log = cfg.renpy_project_dir / "log.txt"
    diagnostics = []
    if runtime_log.exists():
        diagnostics = [line for line in runtime_log.read_text("utf8",errors="replace").splitlines()
                       if "[NANI_WARN]" in line or "failed to load" in line.lower()]
    else:
        diagnostics.append("Missing SDK log")
    if test != "route":
        return {"ok":not diagnostics,"issues":diagnostics}
    result, = [json.loads(line[8:]) for line in text.splitlines() if line.startswith("N2_DONE ")]
    issues = list(result["warnings"]) + diagnostics
    for key,value in case.get("expect",{}).items():
        if result["flags"].get(key) != value:
            issues.append(f"Expected {key}={value}")
    if "minimum_progress" in case and result["persistent_flags"][case["persistent"]] < case["minimum_progress"]:
        issues.append("Progress not saved")
    if not result["events"]:
        issues.append("No story events")
    return dict(result,issues=issues,ok=not issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("configs",nargs="+")
    parser.add_argument("--full", action="store_true", help="Run every case instead of the first check per profile")
    args = parser.parse_args()
    failed = False
    for config in args.configs:
        cfg = ProjectConfig.load(config)
        out = cfg.renpy_project_dir / "regression"
        out.mkdir(exist_ok=True)
        results = {}
        cases = json.loads((cfg.profile_dir/"regression.json").read_text("utf8"))
        if not cases:
            raise ValueError(f"No regression cases in {cfg.profile_dir}")
        for case in cases if args.full else cases[:1]:
            tag = case.get("tag",case["test"])
            try:
                result = check(config,case,out)
            except Exception as exc:
                result = {"ok":False,"error":str(exc)}
            results[tag] = result
            failed |= not result["ok"]
            print(cfg.profile_dir.name,tag,result["ok"],str(result.get("issues",result.get("error","")))[:250],flush=True)
            (out/("results.json" if args.full else "smoke.json")).write_text(json.dumps(results,ensure_ascii=False,indent=2),"utf8")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

"""B8 driver: census of QQ archive (JGS) control events. Aggregates only. Run with python -I -B under cpu_lock."""
import json, shutil, subprocess, sys
from pathlib import Path

if not sys.flags.isolated:
    raise SystemExit("Use python -I -B")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests/hg1"))
import run as hg1  # reuses the audited HG1 source walk and grouping
from fast_check import CORE, FLAGS, compiler_env

BUILD = ROOT / "build/b8"
EXE = BUILD / "census.exe"


def build():
    BUILD.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    subprocess.run([cl, *FLAGS, "/O2", "/MT", "/MP5", "/wd4505", f"/I{ROOT/'core'}", *CORE, HERE / "census.cpp",
                    f"/Fe:{EXE}"], cwd=BUILD, check=True, env=env, timeout=180,
                   )


def main():
    build()
    groups, _, _ = hg1.census()
    wires = []
    for group in groups:
        jgs = [x for x in group if x.format == "jgs" and x.trajectory and x.wire]
        if jgs:
            wires.append(jgs[0].wire)
    run = subprocess.run([EXE], input=("\n".join(wires) + "\n").encode("ascii"), capture_output=True,
                         timeout=600, cwd=ROOT)
    if run.returncode:
        raise SystemExit(f"census exe failed ({run.returncode})")
    counts = json.loads(run.stdout)
    counts["input_trajectories"] = len(wires)
    out = BUILD / "census.json"
    out.write_text(json.dumps(counts, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}: {len(wires)} trajectories, {len(counts)} keys")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit(f"B8 failed ({type(exc).__name__})") from None

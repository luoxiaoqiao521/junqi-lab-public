"""SB1-D08 driver (copy of tests/b8/census.py): R6 no-progress counting and R2 flag-reveal behaviour on the QQ archive (JGS).
Aggregates only. Run with python -I -B under cpu_lock (JUNQI_EV_ROW=SB1-D08)."""
import json, shutil, subprocess, sys
from hashlib import sha256
from pathlib import Path

if not sys.flags.isolated:
    raise SystemExit("Use python -I -B")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests/hg1"))
import run as hg1  # reuses the audited HG1 source walk and grouping
from fast_check import CORE, FLAGS, compiler_env

BUILD = ROOT / "build/sb1"
EXE = BUILD / "d08.exe"


def build():
    BUILD.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    subprocess.run([cl, *FLAGS, "/O2", "/MT", "/MP5", "/wd4505", f"/I{ROOT/'core'}", *CORE, HERE / "d08.cpp",
                    f"/Fe:{EXE}"], cwd=BUILD, check=True, env=env, timeout=180,
                   )


def main():
    build()
    groups, _, _ = hg1.census()
    wires, by_seq = [], {}
    for group in groups:
        jgs = [x for x in group if x.format == "jgs" and x.trajectory and x.wire]
        if jgs:
            wires.append(jgs[0].wire)
            by_seq[jgs[0].seq] = sha256(jgs[0].wire.encode("ascii")).hexdigest()[:16]
    run = subprocess.run([EXE], input=("\n".join(wires) + "\n").encode("ascii"), capture_output=True,
                         timeout=600, cwd=ROOT)
    if run.returncode:
        raise SystemExit(f"d08 exe failed ({run.returncode})")
    # Local view list for replay viewing (record digest per control code); never printed, never committed.
    view = {}
    for line in run.stderr.decode("ascii").splitlines():
        tag, code, seq = line.split()
        view.setdefault(code, []).append(by_seq[int(seq)])
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD / "view_list.json").write_text(json.dumps(view, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    counts = json.loads(run.stdout)
    counts["input_trajectories"] = len(wires)
    out = BUILD / "d08.json"
    out.write_text(json.dumps(counts, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}: {len(wires)} trajectories, {len(counts)} keys")


def show(digest):
    """For the user only (prints local source paths, which may carry names): python -I -B tests/ru1/ru1.py --show <digest>"""
    groups, _, _ = hg1.census()
    for group in groups:
        for x in group:
            if x.format == "jgs" and x.wire and sha256(x.wire.encode("ascii")).hexdigest()[:16] == digest:
                for src in getattr(x, "sources", []):
                    print(getattr(src, "path", src))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--show"]:
        show(sys.argv[2])
        raise SystemExit(0)
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit(f"SB1-D08 failed ({type(exc).__name__})") from None

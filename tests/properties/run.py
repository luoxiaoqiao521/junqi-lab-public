"""Property tests: every bug we have fixed, stated as a rule that must hold (list and reasons: README.md).

usage: python tests/properties/run.py [--prove] [--list] [--only ID ...] [--seed N]
--prove also runs each property against the old, broken code and fails unless the property rejects it. CPU only, files side by side.
Another --seed draws other random cases. Exit 0 only if everything passed and nothing was skipped (skips need --allow-skip).
"""
import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GROUPS = ("engine", "games", "probes", "trainer", "loop", "tooling")
PARALLEL = 6


def python():
    for root in (ROOT, Path(os.environ.get("JUNQI_MAIN", "D:/junqi-lab"))):
        p = root / "build/venv-rocm/Scripts/python.exe"
        if p.is_file():
            return str(p)
    sys.exit("build/venv-rocm not found")


def environment(group):
    dj = os.environ.get("JUNQI_DJ_TRAIN", "D:/junqi-dj") if group == "trainer" else os.environ.get("JUNQI_DJ", "D:/junqi-dj")
    build = os.environ.get("JUNQI_DJ", "D:/junqi-dj") + "/build"
    return dict(os.environ, PYTHONPATH=os.pathsep.join([str(HERE), dj + "/src", dj, build, str(ROOT / "tests/p3b"), str(ROOT / "tools")]),
                PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONWARNINGS="ignore", CUDA_VISIBLE_DEVICES="-1", HIP_VISIBLE_DEVICES="-1",
                OMP_NUM_THREADS="1")


def worker(group, a):
    import base
    __import__("props_" + group)
    for p in base.PROPS.values():
        if a.only and p["id"] not in a.only:
            continue
        if a.list:
            print(json.dumps(dict(id=p["id"], title=p["title"], group=group)), flush=True)
            continue
        t = time.time()
        out = dict(id=p["id"], title=p["title"], group=group, state="ok", note="")
        try:
            p["check"](p["good"](), base.rng(p["id"], a.seed))
        except base.Skip as e:
            out.update(state="skip", note=str(e))
        except Exception as e:
            out.update(state="FAIL", note=where(e))
        if a.prove and out["state"] == "ok":
            try:
                old = p["broken"]()
                try:
                    p["check"](old, base.rng(p["id"], a.seed))
                    out.update(state="NOT PROVEN", note="the old code passes this test")
                except p["rejects"] as e:
                    out.update(state="proven", note=where(e))
            except Exception as e:
                out.update(state="NOT PROVEN", note=where(e))
        out["seconds"] = round(time.time() - t, 1)
        print(json.dumps(out), flush=True)


def where(e):
    tb = e.__traceback__
    while tb and tb.tb_next:
        tb = tb.tb_next
    return f"{type(e).__name__}: {str(e)[:160]}" + (f" ({Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno})" if tb else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prove", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--allow-skip", action="store_true")
    ap.add_argument("--only", nargs="+", default=[])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--worker", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.worker:
        return worker(a.worker, a)
    t, py = time.time(), python()
    flags = [x for x in sys.argv[1:] if x != "--allow-skip"]

    def one(group):
        return subprocess.run([py, "-X", "utf8", "-W", "ignore", str(Path(__file__).resolve()), "--worker", group, *flags], env=environment(group), cwd=str(ROOT),
                              capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    with ThreadPoolExecutor(PARALLEL) as ex:
        done = dict(zip(GROUPS, ex.map(one, GROUPS)))
    rows = [json.loads(x) for g in GROUPS for x in done[g].stdout.splitlines() if x.startswith('{"id"')]
    crashed = [g for g in GROUPS if done[g].returncode]
    for g in crashed:
        print(f"group {g} crashed:\n{done[g].stderr[-1500:]}")
    if a.list:
        for r in rows:
            print(f"{r['id']:<22} {r['title']}")
        return 1 if crashed else 0
    for r in sorted(rows, key=lambda r: r["state"] in ("ok", "proven")):
        print(f"{r['state']:<10} {r['id']:<22} {r['seconds']:5.1f}s  {r['title']}" + (f"\n{'':<11}{r['note']}" if r["note"] else ""))
    good = [r for r in rows if r["state"] in ("ok", "proven")]
    skipped = [r for r in rows if r["state"] == "skip"]
    print(f"{len(good)} of {len(rows)} properties {'proven' if a.prove else 'hold'}, {len(skipped)} skipped, seed {a.seed}, {time.time() - t:.0f} s")
    return 0 if rows and not crashed and len(good) + (len(skipped) if a.allow_skip else 0) == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())

"""Resumable screen of DeepJunqi search vs the same net greedy (A5), using DJ's own CLI (python -m junqi.search).

usage: search_screen.py <out_dir> <pairs> <seed0> [--workers W] [--threads T] [-- extra junqi.search args]
Each pair is one chunk (seed0+i) with its own JSON output; existing outputs are skipped, so a shutdown loses at
most the chunks in flight. Create <out_dir>/stop to finish the running chunks and exit. Summary: --summary.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

Q = "D:/junqi-lab/build/quarantine/deepjunqi"
PY = "D:/junqi-lab/build/venv-train/Scripts/python.exe"
CKPT = Q + "/weights/junqi-policy-gen18118-obs256.pt"
# DJ's reference search configuration (docs/four-dark-search.md, 当前取值建议)
REFERENCE = ["--rollouts", "64", "--worlds", "16", "--max-candidates", "8", "--prior-floor", "0.01", "--depth", "8"]


def summary(out):
    rows = []
    for f in sorted(out.glob("pair-*.json")):
        rows.append(json.loads(f.read_text(encoding="utf-8")))
    return rows


def main():
    argv = sys.argv[1:]
    extra = argv[argv.index("--") + 1:] if "--" in argv else []
    argv = argv[:argv.index("--")] if "--" in argv else argv
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("pairs", type=int, nargs="?", default=0)
    ap.add_argument("seed0", type=int, nargs="?", default=0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.summary:
        for r in summary(out):
            print(json.dumps(r, ensure_ascii=False)[:400])
        return
    env = dict(os.environ, PYTHONPATH=f"{Q}/build;{Q}/src/DeepJunqi-main/src", OMP_NUM_THREADS=str(a.threads),
               MKL_NUM_THREADS=str(a.threads))
    todo = [a.seed0 + i for i in range(a.pairs) if not (out / f"pair-{a.seed0 + i}.json").exists()]
    running = {}
    while (todo or running):
        for seed, p in list(running.items()):
            if p.poll() is not None:
                del running[seed]
        while todo and len(running) < a.workers and not (out / "stop").exists():
            seed = todo.pop(0)
            log = open(out / f"pair-{seed}.log", "w")
            running[seed] = subprocess.Popen(
                [PY, "-X", "utf8", "-m", "junqi.search", "--checkpoint", CKPT, "--pairs", "1", "--seed", str(seed),
                 *REFERENCE, *extra, "--output", str(out / f"pair-{seed}.json")],
                stdout=log, stderr=subprocess.STDOUT, env=env, cwd=str(out), creationflags=0x08000000)
        if (out / "stop").exists() and not running:
            break
        time.sleep(10)


if __name__ == "__main__":
    main()

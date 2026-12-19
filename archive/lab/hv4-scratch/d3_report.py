"""D3 aggregates (mover-team score change vs the recorded game; aggregates only on stdout).
Usage: d3_report.py"""
import json
import os
import numpy as np

O = "D:/junqi-lab/build/consult/hv3/"


def load(name):
    p = O + name
    if not os.path.exists(p):
        return {}
    out = {}
    for line in open(p):
        r = json.loads(line)
        if r["mover"] < 0:
            continue
        t = r["mover"] % 2
        res = r["result"]
        s = 1.0 if res == 1 + t else 0.0 if res == 2 - t else 0.5
        out[(r["dir"], r["index"], r["ply"])] = (r["changed"], s)
    return out


def stat(x):
    x = np.asarray(x, float)
    if len(x) == 0:
        return "n=0"
    se = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else float("nan")
    return f"{x.mean():+.3f}±{se:.3f} (n={len(x)})"


for d in (0, 1):
    meta = {}
    for line in open(f"{O}d3-meta-{d}.txt"):
        a, b, c, s = line.split()
        meta[(a, int(b), int(c))] = float(s)
    name = "both-open" if d == 0 else "four-dark"
    print(f"== {name}: decisions {len(meta)}")
    base = {m: load(f"d3b-{d}-{m}.jsonl") for m in (1, 6, 5)}
    ru = load(f"d3r-{d}.jsonl")
    fo = load(f"d3f-{d}.jsonl")
    for m, lab in ((1, "enemy all"), (6, "enemy moved exact"), (5, "enemy division+")):
        b = base[m]
        if not b:
            print(f"  mask {m} ({lab}): pending")
            continue
        ch = [k for k, v in b.items() if v[0]]
        print(f"  mask {m} ({lab}): changed {len(ch)}/{len(b)} = {len(ch)/len(b):.1%}; "
              f"per decision {stat([b[k][1]-meta[k] for k in b])}; when changed {stat([b[k][1]-meta[k] for k in ch])}")
        if ru:
            both = [k for k in ch if k in ru]
            print(f"    runner-up on same changed decisions {stat([ru[k][1]-meta[k] for k in both])}; "
                  f"paired truth - runner-up {stat([b[k][1]-ru[k][1] for k in both])}")
    if ru:
        print(f"  runner-up all: {stat([v[1]-meta[k] for k, v in ru.items()])}")
    if fo and base[1]:
        both = [k for k in fo if k in base[1]]
        print(f"  oracle keeps seat 4 more (changed decisions): {stat([fo[k][1]-meta[k] for k in both])}; "
              f"paired minus HV1 follow-up {stat([fo[k][1]-base[1][k][1] for k in both])}")

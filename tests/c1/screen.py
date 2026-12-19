"""C1 paired-screen statistics per COMMON.md: pair score = (units of both seatings)/4, mean +- SE over pairs,
z vs 0.5, O'Brien-Fleming looks at 150/300/450 pairs (z 2.91/2.06/1.68), futility 150 < .50, 300 < .515.
Time: ms/move and nodes/move per side from the same games; ratio = A / B.
Usage: screen.py <rows.jsonl>...   (cumulative waves in order)"""
import json
import math
import sys

BOUND = {150: 2.91, 300: 2.06, 450: 1.68}
FUTILE = {150: .50, 300: .515}


def summary(paths):
    rows = [json.loads(line) for p in paths for line in open(p) if line.startswith("{")]
    pairs = {}
    for r in rows:
        pairs.setdefault((r["split"], r["pair"]), []).append(r)
    assert all(len(v) == 2 and {x["swap"] for x in v} == {0, 1} for v in pairs.values()), "incomplete pair"
    s = [sum(x["units"] for x in v) / 4 for v in pairs.values()]
    n = len(s)
    mean = sum(s) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in s) / (n - 1))
    se = sd / math.sqrt(n)
    z = (mean - .5) / se if se > 0 else 0.
    side = {k: [sum(r[k][i] for r in rows) for i in range(3)] for k in ("a", "b")}
    ms = {k: side[k][1] / side[k][0] for k in side}
    nodes = {k: side[k][2] / side[k][0] for k in side}
    out = dict(pairs=n, score=round(mean, 4), se=round(se, 4), z=round(z, 3),
               elo=round(-400 * math.log10(1 / mean - 1), 1) if 0 < mean < 1 else None,
               ms_per_move=[round(ms["a"], 2), round(ms["b"], 2)], nodes_per_move=[round(nodes["a"]), round(nodes["b"])],
               time_ratio=round(ms["a"] / ms["b"], 3), wins_draws_losses=[sum(x["units"] == 2 for x in rows),
                                                                         sum(x["units"] == 1 for x in rows),
                                                                         sum(x["units"] == 0 for x in rows)])
    if n in BOUND:
        out["boundary_z"] = BOUND[n]
        out["verdict"] = ("CROSSED" if z >= BOUND[n] else
                          "FUTILE" if n in FUTILE and mean < FUTILE[n] else
                          "CONTINUE" if n < 450 else "NOT_CROSSED")
    return out


if __name__ == "__main__":
    print(json.dumps(summary(sys.argv[1:])))

"""C0 helpers. `sample <dir> <begin> <end> <out>`: one mid-game decision per recorded game (ply uniform in [30, len-20],
seed 4401). `report <probe.jsonl>`: pre-registered C0 statistics (one JSON line, aggregates only).
Score for the mover's team: win 1, draw or truncation 0.5, loss 0. Arms: 0 HV3, 1 attack (focus), 2 retreat
(risk-averse), 3 recover (risk-seeking), 4 coordinate (protect partner), 5-8 null intents (seeded noise).
Headroom H = mean over cases of [max over arms 1-4] - [max over arms 5-8], game-bootstrap CI (5,000, seed 7).
Rule value R: 2-fold cross-validated gain over arm 0 of the best single-split rule (one public feature, one threshold,
one intent per side), choosing the rule on one half and scoring it on the other.
Gate: H >= 0.05 with CI excluding 0, and R >= 0.03."""
import json
import struct
import sys
from pathlib import Path
import numpy as np

ROOT = Path("D:/junqi-lab/data/derived/hv2")


def sample(d, begin, end, out):
    rng = np.random.default_rng(4401)
    lines = []
    for i in range(int(begin), int(end)):
        f = ROOT / d / f"g-1-{i}.bin"
        if not f.exists():
            continue
        n = (f.stat().st_size - 20) // 4  # header 5 int32, then moves (4 bytes each)
        if n < 60:
            continue
        lines.append(f"{d} {i} {int(rng.integers(30, n - 20))}")
    Path(out).write_text("\n".join(lines) + "\n")
    print(json.dumps(dict(cases=len(lines))))


def score(r):
    t = r["mover"] % 2
    return 1.0 if r["result"] == 1 + t else 0.0 if r["result"] == 2 - t else 0.5


def report(path):
    rows = [json.loads(x) for x in open(path)]
    by = {}
    for r in rows:
        by.setdefault((r["dir"], r["index"], r["ply"]), {})[r["arm"]] = r
    keys = sorted(k for k, v in by.items() if len(v) == 9 and v[0]["mover"] >= 0)
    S = np.array([[score(by[k][a]) for a in range(9)] for k in keys])
    games = np.array([k[1] for k in keys])
    rec = []
    for k in keys:
        b = open(ROOT / k[0] / f"g-1-{k[1]}.bin", "rb").read(20)
        res = struct.unpack("<5i", b)[4]
        rec.append(score(dict(mover=by[k][0]["mover"], result=res)))
    repro = float(np.mean(np.array(rec) == S[:, 0]))
    h = S[:, 1:5].max(1) - S[:, 5:9].max(1)
    rng = np.random.default_rng(7)
    ug = np.unique(games)
    idx = {g: np.flatnonzero(games == g) for g in ug}
    boot = [np.concatenate([idx[g] for g in rng.choice(ug, len(ug))]) for _ in range(5000)]
    H = float(h.mean())
    ci = np.percentile([h[b].mean() for b in boot], [2.5, 97.5])
    # public features at the case: piece counts per seat relative to the mover, ply, no-progress clock
    feats = []
    for k in keys:
        r = by[k][0]
        v, p = r["mover"], r["pieces"]
        mine, partner, e1, e2 = p[v], p[(v + 2) % 4], p[(v + 1) % 4], p[(v + 3) % 4]
        feats.append([mine + partner - e1 - e2, min(mine, partner), min(e1, e2), k[2], r["quiet"]])
    F = np.array(feats, float)
    names = ["team_minus_enemy", "our_weakest", "enemy_weakest", "ply", "quiet"]
    half = np.isin(games, ug[np.random.default_rng(11).permutation(len(ug))[: len(ug) // 2]])

    def best_rule(m):
        best = (-1e9, None)
        for f in range(F.shape[1]):
            for th in np.unique(np.percentile(F[m, f], [25, 50, 75])):
                lo, hi = m & (F[:, f] <= th), m & (F[:, f] > th)
                if lo.sum() < 10 or hi.sum() < 10:
                    continue
                a, b = 1 + S[lo, 1:5].mean(0).argmax(), 1 + S[hi, 1:5].mean(0).argmax()
                gain = (S[lo, a] - S[lo, 0]).sum() + (S[hi, b] - S[hi, 0]).sum()
                if gain > best[0]:
                    best = (gain, (f, th, a, b))
        return best[1]

    def apply(rule, m):
        f, th, a, b = rule
        pick = np.where(F[:, f] <= th, a, b)
        return float((S[m, pick[m]] - S[m, 0]).mean())

    r1, r2 = best_rule(half), best_rule(~half)
    R = (apply(r1, ~half) * (~half).sum() + apply(r2, half) * half.sum()) / len(keys)
    out = dict(cases=len(keys), games=len(ug), arm0_reproduces=round(repro, 4),
               arm_mean_vs_hv3=[round(float((S[:, a] - S[:, 0]).mean()), 4) for a in range(1, 9)],
               first_move_changed=[round(float(np.mean([by[k][a]["changed"] for k in keys])), 3) for a in range(1, 9)],
               headroom=round(H, 4), ci=[round(float(x), 4) for x in ci], h_sd=round(float(h.std(ddof=1)), 4),
               rule_cv_gain=round(float(R), 4),
               rules=[dict(feature=names[r[0]], threshold=float(r[1]), low=int(r[2]), high=int(r[3])) for r in (r1, r2)])
    out["passes"] = bool(H >= 0.05 and ci[0] > 0 and R >= 0.03)
    print(json.dumps(out))


if __name__ == "__main__":
    {"sample": sample, "report": report}[sys.argv[1]](*sys.argv[2:])

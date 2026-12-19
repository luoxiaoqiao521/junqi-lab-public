"""OL0 report: dev log-loss per arm and paired differences with a game-level bootstrap (2,000 resamples, seed 7).
Gate (pre-registered in build/queues/ol0.json): an outcome net passes in a mode if its dev log-loss is at least 2%
below the hand baseline and the 95% bootstrap interval of the difference excludes 0. One JSON line per mode."""
import json
import numpy as np

O = "D:/junqi-lab/build/ol0/"


def per_game(a):
    g, loss = a[0], a[3]
    ids, inv = np.unique(g, return_inverse=True)
    return ids, np.bincount(inv, loss), np.bincount(inv)


def main():
    rng = np.random.default_rng(7)
    for dark in (0, 1):
        arms = {k: np.load(f"{O}loss-{dark}-{k}.npy") for k in ("hand", "value", "aux")}
        ids, base_sum, n = per_game(arms["hand"])
        sums = {k: per_game(v)[1] for k, v in arms.items()}
        boot = rng.integers(len(ids), size=(2000, len(ids)))
        out = dict(dark=dark, games=len(ids), rows=int(n.sum()),
                   loss={k: round(float(v.sum() / n.sum()), 4) for k, v in sums.items()})
        for a, b in (("value", "hand"), ("aux", "hand"), ("aux", "value")):
            d = sums[a] - sums[b]
            est = d.sum() / n.sum()
            bs = d[boot].sum(1) / n[boot].sum(1)
            rel = est / (sums[b].sum() / n.sum())
            per = d / n  # per-game mean difference: its sd is the power assumption to check
            out[f"{a}-{b}"] = dict(diff=round(float(est), 4), rel=round(float(rel), 4),
                                   ci=[round(float(x), 4) for x in np.percentile(bs, [2.5, 97.5])],
                                   game_sd=round(float(per.std(ddof=1)), 4))
        h = arms["hand"]
        for k in ("value", "aux"):
            out[f"{k}_by_phase"] = []
            for lo, hi in ((0, 60), (60, 160), (160, 10 ** 6)):
                m = (h[1] >= lo) & (h[1] < hi)
                out[f"{k}_by_phase"].append(round(float(arms[k][3][m].mean() - h[3][m].mean()), 4))
        for k in ("value", "aux"):
            r = out[f"{k}-hand"]
            out[f"{k}_passes"] = r["rel"] <= -0.02 and r["ci"][1] < 0
        print(json.dumps(out))


if __name__ == "__main__":
    main()

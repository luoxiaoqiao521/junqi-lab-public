"""OL0e report (four-dark; pre-registered in build/queues/ol0e.json). Model: mean probability of 5 seeds, each trained
for exactly 4 epochs (no early stopping) on ~6,400 split-0 games. Fresh dev: h3 = 400 new split-1 games (1200-1599).
Gate: ensemble >= 2% below hand on h3 with the 95% game-bootstrap CI excluding 0. Per-seed results reported, not gated."""
import json
import numpy as np

O = "D:/junqi-lab/build/ol0/"


def bce(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def main():
    rng = np.random.default_rng(7)
    hand = np.load(f"{O}loss-1-hand-e400.npy")
    seeds = [np.load(f"{O}loss-1-value-e400s{s}.npy") for s in range(1, 6)]
    ens = bce(np.mean([x[4] for x in seeds], 0), hand[2])
    ids, inv = np.unique(hand[0], return_inverse=True)
    n, hs, es = np.bincount(inv), np.bincount(inv, hand[3]), np.bincount(inv, ens)
    d = es - hs
    boot = rng.integers(len(n), size=(2000, len(n)))
    ci = np.percentile(d[boot].sum(1) / n[boot].sum(1), [2.5, 97.5])
    h = hs.sum() / n.sum()
    rel = d.sum() / n.sum() / h
    out = dict(dark=1, dev="h3", games=len(n), rows=int(n.sum()), hand=round(float(h), 4),
               ensemble=round(float(es.sum() / n.sum()), 4), rel=round(float(rel), 4),
               ci=[round(float(x), 4) for x in ci], seeds_rel=[round(float(x[3].mean() / h - 1), 4) for x in seeds],
               game_sd=round(float((d / n).std(ddof=1)), 4))
    out["passes"] = bool(rel <= -0.02 and ci[1] < 0)
    print(json.dumps(out))


if __name__ == "__main__":
    main()

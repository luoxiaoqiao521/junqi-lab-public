"""OL0d report (four-dark, ~6,400 training games; pre-registered in build/queues/ol0d-train.json; dev = h1 + h2).
Gate: the 3-seed ensemble (mean probability) is >= 2% below hand with the 95% game-bootstrap CI excluding 0, and
every seed alone is >= 1.5% below hand. Also reports the gain per doubling against the OL0c seeds (3,200 games)."""
import json
import numpy as np

O = "D:/junqi-lab/build/ol0/"


def per_game(g, loss):
    ids, inv = np.unique(g, return_inverse=True)
    return np.bincount(inv, loss), np.bincount(inv)


def bce(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def ensemble(tags):
    ps = [np.load(f"{O}loss-1-value-{t}.npy") for t in tags]
    return bce(np.mean([p[4] for p in ps], 0), ps[0][2]), [float(p[3].mean()) for p in ps]


def main():
    rng = np.random.default_rng(7)
    hand = np.load(f"{O}loss-1-hand-x400.npy")
    hs, n = per_game(hand[0], hand[3])
    h = hs.sum() / n.sum()
    ens, seeds = ensemble(["x400s1", "x400s2", "x400s3"])
    es, _ = per_game(hand[0], ens)
    d = es - hs
    boot = rng.integers(len(n), size=(2000, len(n)))
    ci = np.percentile(d[boot].sum(1) / n[boot].sum(1), [2.5, 97.5])
    rel = d.sum() / n.sum() / h
    prev, _ = ensemble(["x200", "x200s2", "x200s3"])
    out = dict(dark=1, games=len(n), hand=round(float(h), 4), ensemble=round(float(es.sum() / n.sum()), 4),
               rel=round(float(rel), 4), ci=[round(float(x), 4) for x in ci],
               seeds_rel=[round(s / float(hand[3].mean()) - 1, 4) for s in seeds],
               gain_per_doubling=round(float(prev.mean() - ens.mean()), 4))
    out["passes"] = rel <= -0.02 and ci[1] < 0 and all(r <= -0.015 for r in out["seeds_rel"])
    print(json.dumps(out))


if __name__ == "__main__":
    main()

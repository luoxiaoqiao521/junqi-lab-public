"""OL0c report (four-dark, pre-registered in build/queues/ol0c.json; dev = h1 + h2, 400 games).
Gate: the outcome net (value or resid) at ~3,200 training games passes if its dev log-loss is >= 2% below hand
with the 95% game-bootstrap CI excluding 0. Curve: the value net's loss at 1,614 games (OL0b) vs ~3,200 games."""
import json
import numpy as np

O = "D:/junqi-lab/build/ol0/"


def per_game(a):
    ids, inv = np.unique(a[0], return_inverse=True)
    return np.bincount(inv, a[3]), np.bincount(inv)


def main():
    rng = np.random.default_rng(7)
    hand = np.load(f"{O}loss-1-hand-x200.npy")
    hs, n = per_game(hand)
    boot = rng.integers(len(n), size=(2000, len(n)))
    out = dict(dark=1, games=len(n), hand=round(float(hs.sum() / n.sum()), 4))
    for arm in ("value", "resid"):
        s, _ = per_game(np.load(f"{O}loss-1-{arm}-x200.npy"))
        d = s - hs
        bs = d[boot].sum(1) / n[boot].sum(1)
        est = d.sum() / n.sum()
        out[arm] = dict(loss=round(float(s.sum() / n.sum()), 4), rel=round(float(est / (hs.sum() / n.sum())), 4),
                        ci=[round(float(x), 4) for x in np.percentile(bs, [2.5, 97.5])])
        out[f"{arm}_passes"] = out[arm]["rel"] <= -0.02 and out[arm]["ci"][1] < 0
    prev = float(np.load(f"{O}loss-1-value-f100.npy")[3].mean())
    out["value_gain_per_doubling"] = round(prev - out["value"]["loss"], 4)
    print(json.dumps(out))


if __name__ == "__main__":
    main()

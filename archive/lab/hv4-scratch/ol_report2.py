"""OL0b report (pre-registered in build/queues/ol0b.json; dev = h1 + h2, 400 games per mode).
Gate A (residual): resid passes in a mode if its dev log-loss is >= 2% below hand and the 95% game-bootstrap CI
of the difference excludes 0. Gate B (data): the outcome-only net's loss at 25/50/100% of the training games; data is
the constraint if loss(50%) - loss(100%) >= 0.003 and the log2-linear trend reaches the hand loss within 3 more doublings."""
import json
import numpy as np

O = "D:/junqi-lab/build/ol0/"


def per_game(a):
    ids, inv = np.unique(a[0], return_inverse=True)
    return np.bincount(inv, a[3]), np.bincount(inv)


def main():
    rng = np.random.default_rng(7)
    for dark in (0, 1):
        f = lambda arm, tag: np.load(f"{O}loss-{dark}-{arm}-{tag}.npy")
        hand = f("hand", "f100")
        hs, n = per_game(hand)
        boot = rng.integers(len(n), size=(2000, len(n)))
        out = dict(dark=dark, games=len(n), rows=int(n.sum()), hand=round(float(hs.sum() / n.sum()), 4))

        def versus(a):
            s, _ = per_game(a)
            d = s - hs
            bs = d[boot].sum(1) / n[boot].sum(1)
            est = d.sum() / n.sum()
            return dict(loss=round(float(s.sum() / n.sum()), 4), rel=round(float(est / (hs.sum() / n.sum())), 4),
                        ci=[round(float(x), 4) for x in np.percentile(bs, [2.5, 97.5])],
                        game_sd=round(float((d / n).std(ddof=1)), 4))
        out["resid"] = versus(f("resid", "f100"))
        out["resid_passes"] = out["resid"]["rel"] <= -0.02 and out["resid"]["ci"][1] < 0
        curve = [versus(f("value", t))["loss"] for t in ("f25", "f50", "f100")]
        out["curve"] = curve
        slope = (curve[2] - curve[0]) / 2  # per doubling
        gap = curve[2] - out["hand"]
        out["doublings_to_hand"] = round(gap / -slope, 2) if slope < 0 else None
        out["data_is_constraint"] = (curve[1] - curve[2] >= 0.003 and slope < 0 and gap / -slope <= 3)
        print(json.dumps(out))


if __name__ == "__main__":
    main()

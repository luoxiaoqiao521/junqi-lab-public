"""Offline: is belief v4's negative bomb information (bomb-info, IG -0.144 bits/piece) only miscalibration?

usage: belief_calib.py <rows.jsonl> [<rows.jsonl> ...] [--boot 1000]
Reads bomb_info.py per-piece rows (q = rule-prior bomb frequency, p = v4 bomb frequency over M worlds, y = truth;
diagnostic labels). Fits on half of the games and scores on the other half (2-fold by game, both directions):
  T    temperature on v4:            logit p' = logit(ps) / T
  A    affine on v4:                 logit p' = a * logit(ps) + c
  POOL prior + v4 (log-linear pool): logit p' = a * logit(ps) + b * logit(q) + c
  Q    affine on the prior only:     logit p' = b * logit(q) + c          (control: what calibration alone buys)
Reports IG in bits per unresolved piece against the raw prior q (CE_q - CE_model), with a game-clustered bootstrap
95% CI. Reading: POOL - Q > 0 with CI above 0 means v4 carries bomb information beyond the prior once calibrated
(belief-into-observation / B1 worth testing); POOL ~= Q means v4 adds nothing the prior lacks.
"""
import argparse
import json

import numpy as np

M = 64  # worlds per decision in the bomb-info run (bomb_info.py --worlds default)


def logit(x):
    x = np.clip(x, 1e-6, 1 - 1e-6)
    return np.log(x / (1 - x))


def fit_logistic(X, y, iters=50, ridge=1e-6):
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        z = X @ w
        p = 1 / (1 + np.exp(-z))
        g = X.T @ (p - y) + ridge * w
        H = (X * (p * (1 - p))[:, None]).T @ X + ridge * np.eye(len(w))
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-9:
            break
    return w


def fit_temperature(lp, y):
    best = None
    for T in np.exp(np.linspace(np.log(0.2), np.log(20), 400)):
        p = 1 / (1 + np.exp(-lp / T))
        ce = -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))
        if best is None or ce < best[0]:
            best = (ce, T)
    return best[1]


def ce_bits(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log2(p) + (1 - y) * np.log2(1 - p))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="+")
    ap.add_argument("--boot", type=int, default=1000)
    a = ap.parse_args()
    rows = [json.loads(l) for f in a.rows for l in open(f, encoding="utf-8") if l.startswith('{"game"')]
    y = np.array([r["y"] for r in rows], float)
    q = np.array([r["q"] for r in rows], float)
    p = np.array([r["p"] for r in rows], float)
    ps = (p * M + q) / (M + 1)  # bomb_info.py's prior-anchored smoothing
    game = np.array([hash((r["seed"], r["game"])) for r in rows])
    ugames = np.unique(game)
    rng = np.random.default_rng(0)
    fold_of = dict(zip(ugames, rng.permutation(len(ugames)) % 2))
    fold = np.array([fold_of[g] for g in game])
    lq, lp = logit(q), logit(ps)
    one = np.ones_like(y)
    designs = {"A": np.c_[lp, one], "POOL": np.c_[lp, lq, one], "Q": np.c_[lq, one]}
    pred = {k: np.zeros_like(y) for k in ("raw_v4", "T", *designs)}
    pred["raw_v4"] = ps
    params = {}
    for f in (0, 1):
        tr, te = fold != f, fold == f
        T = fit_temperature(lp[tr], y[tr])
        pred["T"][te] = 1 / (1 + np.exp(-lp[te] / T))
        params.setdefault("T", []).append(round(float(T), 3))
        for k, X in designs.items():
            w = fit_logistic(X[tr], y[tr])
            pred[k][te] = 1 / (1 + np.exp(-(X[te] @ w)))
            params.setdefault(k, []).append([round(float(v), 3) for v in w])
    ce_q = ce_bits(q, y)
    gidx = {g: i for i, g in enumerate(ugames)}
    gi = np.array([gidx[g] for g in game])

    def clustered(diff):
        sums = np.bincount(gi, weights=diff, minlength=len(ugames))
        counts = np.bincount(gi, minlength=len(ugames))
        point = sums.sum() / counts.sum()
        boots = []
        for _ in range(a.boot):
            s = rng.integers(len(ugames), size=len(ugames))
            boots.append(sums[s].sum() / counts[s].sum())
        lo, hi = np.percentile(boots, [2.5, 97.5])
        return dict(ig=round(float(point), 4), lo=round(float(lo), 4), hi=round(float(hi), 4))

    out = dict(stage="belief_calib", rows=len(rows), games=len(ugames), bomb_rate=round(float(y.mean()), 4),
               params=params)
    for k, v in pred.items():
        out[f"ig_{k}"] = clustered(ce_q - ce_bits(v, y))
    out["pool_minus_q"] = clustered(ce_bits(pred["Q"], y) - ce_bits(pred["POOL"], y))
    for lo_, hi_ in ((0, 39), (40, 99), (100, 10 ** 9)):
        m = np.array([lo_ <= r["ply"] <= hi_ for r in rows])
        d = ce_bits(pred["Q"][m], y[m]) - ce_bits(pred["POOL"][m], y[m])
        sums = np.bincount(gi[m], weights=d, minlength=len(ugames))
        out[f"pool_minus_q_ply{lo_}-{hi_}"] = round(float(sums.sum() / m.sum()), 4)
    print(json.dumps(out))


if __name__ == "__main__":
    main()

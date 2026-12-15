"""Belief plateau diagnosis (aggregates only): learning curve over training games, train-vs-dev gap,
and where the remaining dev loss sits. Usage: curve.py <dark>"""
import json
import sys
from time import monotonic
import numpy as np
import lightgbm as lgb

W = "D:/junqi-lab/data/derived/hv2/"
C = 160


def inputs(d):
    hv1 = d[:, 6:18].astype(np.float64)
    x = np.concatenate([d[:, 1:2], d[:, 3:4], d[:, 6:158]], axis=1)
    return x, np.log(np.maximum(hv1, 1e-4)), hv1


def probs(raw, hv1):
    raw = raw - raw.max(axis=1, keepdims=True)
    p = np.exp(raw) * (hv1 > 0)
    return p / p.sum(axis=1, keepdims=True)


def nll(p, y):
    return -np.log(np.maximum(p[np.arange(len(p)), y], 1e-9))


def fit(tr, rounds=600):
    rng = np.random.default_rng(7)
    games = np.unique(tr[:, 0])
    val = np.isin(tr[:, 0], rng.choice(games, size=max(1, len(games) // 10), replace=False))
    xf, initf, _ = inputs(tr[~val]); xv, initv, _ = inputs(tr[val])
    params = dict(objective="multiclass", num_class=12, learning_rate=.06, num_leaves=63, min_data_in_leaf=200,
                  lambda_l2=5., feature_fraction=.7, bagging_fraction=.7, bagging_freq=1, max_bin=63,
                  num_threads=10, deterministic=True, seed=11, verbosity=-1)
    d1 = lgb.Dataset(xf, label=tr[~val, 4].astype(int), init_score=initf)
    d2 = lgb.Dataset(xv, label=tr[val, 4].astype(int), init_score=initv, reference=d1)
    return lgb.train(params, d1, num_boost_round=rounds, valid_sets=[d2], callbacks=[lgb.early_stopping(30, verbose=False)])


def main():
    dark = int(sys.argv[1])
    tr = np.fromfile(f"{W}probe-train32-{dark}.f32" if dark else f"{W}probe-train2-{dark}.f32", dtype="<f4").reshape(-1, C)
    te = np.fromfile(f"{W}probe-test2-{dark}.f32", dtype="<f4").reshape(-1, C)
    games = np.unique(tr[:, 0])
    rng = np.random.default_rng(3)
    order = rng.permutation(games)
    xt, initt, hv1t = inputs(te)
    yt = te[:, 4].astype(int)
    base = nll(hv1t / hv1t.sum(1, keepdims=True), yt)
    top = yt >= 9
    print(json.dumps(dict(dark=dark, train_games=len(games), dev_rows=len(te), hv1_dev=round(float(base.mean()), 4),
                          hv1_dev_top=round(float(base[top].mean()), 4))), flush=True)
    for n in (62, 125, 250, 500, len(games)):
        if n > len(games):
            continue
        t0 = monotonic()
        sub = tr[np.isin(tr[:, 0], order[:n])]
        m = fit(sub)
        p = probs(m.predict(xt, raw_score=True) + initt, hv1t)
        dev = nll(p, yt)
        xs, inits, hv1s = inputs(sub[:300000])
        ps = probs(m.predict(xs, raw_score=True) + inits, hv1s)
        trn = nll(ps, sub[:300000, 4].astype(int))
        hv1_tr = nll(hv1s / hv1s.sum(1, keepdims=True), sub[:300000, 4].astype(int))
        print(json.dumps(dict(games=int(n), rows=len(sub), iters=m.best_iteration, dev=round(float(dev.mean()), 4),
                              dev_top=round(float(dev[top].mean()), 4), train=round(float(trn.mean()), 4),
                              hv1_train=round(float(hv1_tr.mean()), 4), seconds=round(monotonic() - t0))), flush=True)


if __name__ == "__main__":
    main()

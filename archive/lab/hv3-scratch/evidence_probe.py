"""Learned per-move evidence (aggregates only). A move model P(mover rank | public move features) is
trained on self-play moves (labels from finished games), cross-fitted over training games. Each piece's
evidence before a decision = sum over its earlier moves of log P(r|move) - log P(r|a move happened).
The summed evidence is added to the stacked belief model; dev log-loss is compared with and without it.
Usage: evidence_probe.py <dark>"""
import json
import sys
import numpy as np
import lightgbm as lgb

W = "D:/junqi-lab/data/derived/hv2/"
MOVE_X = list(range(5, 80))


def move_model(mv, rounds=300):
    params = dict(objective="multiclass", num_class=12, learning_rate=.05, num_leaves=31, min_data_in_leaf=100,
                  lambda_l2=5., feature_fraction=.8, max_bin=63, num_threads=10, deterministic=True, seed=5, verbosity=-1)
    return lgb.train(params, lgb.Dataset(mv[:, MOVE_X], label=mv[:, 4].astype(int)), num_boost_round=rounds)


def llr(model, mv, base):
    p = np.maximum(model.predict(mv[:, MOVE_X]), 1e-6)
    return np.log(p) - np.log(np.maximum(base, 1e-6))


def piece_evidence(rows, mv, ev):
    """Sum of each piece's move evidence strictly before the row's ply."""
    key_m = mv[:, 0].astype(np.int64) * 10**5 + mv[:, 2].astype(np.int64) * 10**3 + mv[:, 3].astype(np.int64)
    key_r = rows[:, 0].astype(np.int64) * 10**5 + rows[:, 158].astype(np.int64) * 10**3 + \
        (rows[:, 45].astype(np.int64) * 100 + rows[:, 46].astype(np.int64))
    order = np.lexsort((mv[:, 1], key_m))
    km, plies, cum = key_m[order], mv[order, 1], np.cumsum(ev[order], axis=0)
    start = {}
    for i, k in enumerate(km):
        start.setdefault(k, i)
    out = np.zeros((len(rows), 13), np.float32)
    for i in range(len(rows)):
        s = start.get(key_r[i])
        if s is None:
            continue
        e = s
        while e < len(km) and km[e] == key_r[i] and plies[e] < rows[i, 1]:
            e += 1
        if e > s:
            out[i, :12] = cum[e - 1] - (cum[s - 1] if s > 0 else 0)
            out[i, 12] = e - s
    return out


def stacked(tr, te, extra_tr=None, extra_te=None):
    def x(d, extra):
        base = np.concatenate([d[:, 1:2], d[:, 3:4], d[:, 6:158]], axis=1)
        return base if extra is None else np.concatenate([base, extra], axis=1)
    hv1, hv1t = tr[:, 6:18].astype(np.float64), te[:, 6:18].astype(np.float64)
    rng = np.random.default_rng(7)
    games = np.unique(tr[:, 0])
    val = np.isin(tr[:, 0], rng.choice(games, size=len(games) // 10, replace=False))
    params = dict(objective="multiclass", num_class=12, learning_rate=.06, num_leaves=63, min_data_in_leaf=200,
                  lambda_l2=5., feature_fraction=.7, bagging_fraction=.7, bagging_freq=1, max_bin=63,
                  num_threads=10, deterministic=True, seed=11, verbosity=-1)
    X, y = x(tr, extra_tr), tr[:, 4].astype(int)
    init = np.log(np.maximum(hv1, 1e-4))
    d1 = lgb.Dataset(X[~val], label=y[~val], init_score=init[~val])
    d2 = lgb.Dataset(X[val], label=y[val], init_score=init[val], reference=d1)
    m = lgb.train(params, d1, 600, valid_sets=[d2], callbacks=[lgb.early_stopping(30, verbose=False)])
    raw = m.predict(x(te, extra_te), raw_score=True) + np.log(np.maximum(hv1t, 1e-4))
    raw -= raw.max(1, keepdims=True)
    p = np.exp(raw) * (hv1t > 0); p /= p.sum(1, keepdims=True)
    yt = te[:, 4].astype(int)
    nll = -np.log(np.maximum(p[np.arange(len(p)), yt], 1e-9))
    top, moved = yt >= 9, te[:, 30] > 0
    return dict(iters=m.best_iteration, dev=round(float(nll.mean()), 4), dev_top=round(float(nll[top].mean()), 4),
                dev_top_moved=round(float(nll[top & moved].mean()), 4))


def main():
    dark = int(sys.argv[1])
    tr = np.fromfile(f"{W}probe-train2-{dark}.f32", dtype="<f4").reshape(-1, 160)
    te = np.fromfile(f"{W}probe-test2-{dark}.f32", dtype="<f4").reshape(-1, 160)
    mv = np.fromfile(f"{W}moves-train-{dark}.f32", dtype="<f4").reshape(-1, 80)
    mvt = np.fromfile(f"{W}moves-test-{dark}.f32", dtype="<f4").reshape(-1, 80)
    base = np.bincount(mv[:, 4].astype(int), minlength=12) / len(mv)
    games = np.unique(mv[:, 0])
    fold = np.isin(mv[:, 0], games[::2])
    ev = np.zeros((len(mv), 12))
    for f in (fold, ~fold):  # cross-fit: evidence for a game comes from a model that never saw it
        ev[f] = llr(move_model(mv[~f]), mv[f], base)
    full = move_model(mv)
    evt = llr(full, mvt, base)
    yt = mvt[:, 4].astype(int)
    pm = np.maximum(full.predict(mvt[:, MOVE_X]), 1e-9)
    print(json.dumps(dict(moves_train=len(mv), moves_dev=len(mvt),
                          move_model_dev_nll=round(float(-np.log(pm[np.arange(len(pm)), yt]).mean()), 4),
                          base_rate_nll=round(float(-np.log(np.maximum(base[yt], 1e-9)).mean()), 4))), flush=True)
    e_tr, e_te = piece_evidence(tr, mv, ev), piece_evidence(te, mvt, evt)
    print(json.dumps(dict(rows_with_evidence_train=float((e_tr[:, 12] > 0).mean()), rows_with_evidence_dev=float((e_te[:, 12] > 0).mean()))), flush=True)
    print(json.dumps(dict(model="base", **stacked(tr, te))), flush=True)
    print(json.dumps(dict(model="base+move_evidence", **stacked(tr, te, e_tr, e_te))), flush=True)


if __name__ == "__main__":
    main()

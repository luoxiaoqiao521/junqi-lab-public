"""Feature-family probe (aggregates only): which missing information lowers dev log-loss?
Families are computed from existing dump rows grouped by decision and seat:
  F1 seat context, F2 origin neighbours, F3 move-order timing, F4 cross-seat team context.
Usage: families.py <dark> <train_games>"""
import json
import sys
from time import monotonic
import numpy as np
import lightgbm as lgb

W = "D:/junqi-lab/data/derived/hv2/"
C = 160
TOP = [9, 10, 11]


def groups(key):
    order = np.argsort(key, kind="stable")
    cuts = np.flatnonzero(np.diff(key[order])) + 1
    return np.split(order, cuts)


def family_features(d):
    n = len(d)
    hv1 = d[:, 6:18].astype(np.float64)
    moves, first, hits = d[:, 30], d[:, 33], d[:, 31]
    fr, fc = d[:, 45].astype(int), d[:, 46].astype(int)
    f1 = np.zeros((n, 3 + 12 + 3), np.float32)
    f2 = np.zeros((n, 8), np.float32)
    f3 = np.zeros((n, 3), np.float32)
    f4 = np.zeros((n, 6), np.float32)
    decision = d[:, 0].astype(np.int64) * 100000 + d[:, 1].astype(np.int64) * 10 + d[:, 2].astype(np.int64)
    seat_key = decision * 10 + d[:, 158].astype(np.int64)
    for g in groups(seat_key):
        rows = hv1[g]
        total = rows.sum(axis=0)
        for j, r in enumerate(TOP):  # share of the seat's expected count of each top rank
            f1[g, j] = rows[:, r] / max(total[r], 1e-9)
        f1[g, 3:15] = total
        m = moves[g]
        f1[g, 15] = (m > 0).sum()
        f1[g, 16] = hits[g].sum()
        f1[g, 17] = (rows[:, TOP].sum(axis=1) > .5).sum()
        moved_first = np.where(m > 0, first[g], 1e9)
        rank = np.argsort(np.argsort(moved_first))
        f3[g, 0] = np.where(m > 0, rank, -1)
        f3[g, 1] = np.where(m > 0, rank / max(1, (m > 0).sum()), -1)
        f3[g, 2] = (m > 0).mean()
        r, c = fr[g], fc[g]
        top = rows[:, TOP].sum(axis=1)
        for i in range(len(g)):
            dr, dc = np.abs(r - r[i]), np.abs(c - c[i])
            nb = (np.maximum(dr, dc) == 1)
            behind = (c == c[i]) & (r == r[i] + 1)
            k = nb.sum()
            f2[g[i]] = [k, top[nb].mean() if k else -1, rows[nb, 2].mean() if k else -1, rows[nb, 1].mean() if k else -1,
                        (m[nb] > 0).mean() if k else -1, top[behind].mean() if behind.any() else -1,
                        rows[behind, 1].mean() if behind.any() else -1, top[nb].max() if k else -1]
    for g in groups(decision):
        seats = d[g, 158].astype(int)
        rel = d[g, 3].astype(int)
        top = hv1[g][:, TOP].sum(axis=1)
        for s in np.unique(seats):
            mine = seats == s
            other = ~mine
            same_rel = other & (rel == rel[mine][0])
            f4[g[mine], 0] = top[other].sum()
            f4[g[mine], 1] = (moves[g][other] > 0).mean() if other.any() else -1
            f4[g[mine], 2] = top[same_rel].sum() if same_rel.any() else -1
            f4[g[mine], 3] = other.sum()
            f4[g[mine], 4] = hits[g][other].sum()
            f4[g[mine], 5] = len(np.unique(seats))
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4}


def base_inputs(d):
    hv1 = d[:, 6:18].astype(np.float64)
    return np.concatenate([d[:, 1:2], d[:, 3:4], d[:, 6:158]], axis=1), np.log(np.maximum(hv1, 1e-4)), hv1


def evaluate(tr, te, fam_tr, fam_te, names):
    x, init, _ = base_inputs(tr)
    xt, initt, hv1t = base_inputs(te)
    if names:
        x = np.concatenate([x] + [fam_tr[k] for k in names], axis=1)
        xt = np.concatenate([xt] + [fam_te[k] for k in names], axis=1)
    rng = np.random.default_rng(7)
    games = np.unique(tr[:, 0])
    val = np.isin(tr[:, 0], rng.choice(games, size=len(games) // 10, replace=False))
    params = dict(objective="multiclass", num_class=12, learning_rate=.06, num_leaves=63, min_data_in_leaf=200,
                  lambda_l2=5., feature_fraction=.7, bagging_fraction=.7, bagging_freq=1, max_bin=63,
                  num_threads=10, deterministic=True, seed=11, verbosity=-1)
    y = tr[:, 4].astype(int)
    d1 = lgb.Dataset(x[~val], label=y[~val], init_score=init[~val])
    d2 = lgb.Dataset(x[val], label=y[val], init_score=init[val], reference=d1)
    m = lgb.train(params, d1, num_boost_round=600, valid_sets=[d2], callbacks=[lgb.early_stopping(30, verbose=False)])
    raw = m.predict(xt, raw_score=True) + initt
    raw -= raw.max(axis=1, keepdims=True)
    p = np.exp(raw) * (hv1t > 0)
    p /= p.sum(axis=1, keepdims=True)
    yt = te[:, 4].astype(int)
    nll = -np.log(np.maximum(p[np.arange(len(p)), yt], 1e-9))
    top = yt >= 9
    unmoved = te[:, 30] == 0
    return dict(families="+".join(names) or "base", iters=m.best_iteration, dev=round(float(nll.mean()), 4),
                dev_top=round(float(nll[top].mean()), 4), dev_top_unmoved=round(float(nll[top & unmoved].mean()), 4),
                dev_top_moved=round(float(nll[top & ~unmoved].mean()), 4))


def main():
    dark, n_games = int(sys.argv[1]), int(sys.argv[2])
    t0 = monotonic()
    tr = np.fromfile(f"{W}probe-train2-{dark}.f32", dtype="<f4").reshape(-1, C)
    games = np.unique(tr[:, 0])[:n_games]
    tr = tr[np.isin(tr[:, 0], games)]
    te = np.fromfile(f"{W}probe-test2-{dark}.f32", dtype="<f4").reshape(-1, C)
    fam_tr, fam_te = family_features(tr), family_features(te)
    print(json.dumps(dict(dark=dark, train_rows=len(tr), dev_rows=len(te), feature_seconds=round(monotonic() - t0))), flush=True)
    for names in ([], ["F1"], ["F2"], ["F3"], ["F4"], ["F1", "F2", "F3", "F4"]):
        print(json.dumps(evaluate(tr, te, fam_tr, fam_te, names)), flush=True)


if __name__ == "__main__":
    main()

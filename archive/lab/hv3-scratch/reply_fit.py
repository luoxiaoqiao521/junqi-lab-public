"""Learned reply model probe (aggregates only): LightGBM lambdarank over HV1's reply-law candidates,
label = the reply the opponent actually played. Compares top-k hit rates with the reply law's own
ranking on development games. Usage: reply_fit.py <dark> [save_model]"""
import json
import sys
import numpy as np
import lightgbm as lgb

W = "D:/junqi-lab/data/derived/hv2/"
X = list(range(4, 40))


def load(tag, dark):
    d = np.fromfile(f"{W}reply-{tag}-{dark}.f32", dtype="<f4").reshape(-1, 40)
    key = d[:, 0].astype(np.int64)
    order = np.argsort(key, kind="stable")
    d = d[order]
    _, sizes = np.unique(d[:, 0].astype(np.int64), return_counts=True)
    return d, sizes


def hits(score, d, sizes):
    out = {1: 0, 2: 0, 4: 0}
    nll, start = 0.0, 0
    for n in sizes:
        s, y = score[start:start + n], d[start:start + n, 3]
        start += n
        if y.sum() == 0:
            continue
        chosen = int(np.argmax(y))
        better = int((s > s[chosen]).sum())
        for k in out:
            out[k] += better < k
        z = s - s.max()
        nll += -(z[chosen] - np.log(np.exp(z).sum()))
    return {f"top{k}": round(float(v) / len(sizes), 4) for k, v in out.items()} | {"nll": round(float(nll) / len(sizes), 4)}


def main():
    dark = int(sys.argv[1])
    tr, gtr = load("train", dark)
    te, gte = load("test", dark)
    law = hits(te[:, 5], te, gte)  # log reply-law weight
    print(json.dumps(dict(model="reply_law", positions=len(gte), **law)), flush=True)
    games = np.unique((tr[:, 0] // 1000).astype(np.int64))
    rng = np.random.default_rng(3)
    val_games = rng.choice(games, size=len(games) // 10, replace=False)
    pos_game = (tr[np.cumsum(np.r_[0, gtr[:-1]]), 0] // 1000).astype(np.int64)
    vg = np.isin(pos_game, val_games)
    row_v = np.repeat(vg, gtr)
    params = dict(objective="lambdarank", lambdarank_truncation_level=8, eval_at=[1, 2], learning_rate=.05,
                  num_leaves=63, min_data_in_leaf=200, feature_fraction=.8, bagging_fraction=.8, bagging_freq=1,
                  max_bin=63, num_threads=10, deterministic=True, seed=9, verbosity=-1)
    d1 = lgb.Dataset(tr[~row_v][:, X], label=tr[~row_v, 3], group=gtr[~vg])
    d2 = lgb.Dataset(tr[row_v][:, X], label=tr[row_v, 3], group=gtr[vg], reference=d1)
    m = lgb.train(params, d1, 800, valid_sets=[d2], callbacks=[lgb.early_stopping(40, verbose=False)])
    learned = hits(m.predict(te[:, X], num_threads=10), te, gte)
    print(json.dumps(dict(model="learned", iters=m.best_iteration, **learned)), flush=True)
    gain = m.feature_importance("gain")
    print(json.dumps(dict(top_features=[int(X[i]) for i in np.argsort(gain)[::-1][:12]])), flush=True)
    if len(sys.argv) > 2:
        m.save_model(sys.argv[2], num_iteration=m.best_iteration)


if __name__ == "__main__":
    main()

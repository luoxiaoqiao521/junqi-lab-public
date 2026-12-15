"""Layout-memorisation check (aggregates only): train on 250 fit-split games, score on the other
fit-split games (layouts recur) and on dev-split games (unseen families), with and without origin features."""
import json
import numpy as np
import lightgbm as lgb

W = "D:/junqi-lab/data/derived/hv2/"
tr_all = np.fromfile(f"{W}probe-train2-1.f32", dtype="<f4").reshape(-1, 160)
te = np.fromfile(f"{W}probe-test2-1.f32", dtype="<f4").reshape(-1, 160)
games = np.unique(tr_all[:, 0])
a, b = games[:250], games[250:]
tr, other = tr_all[np.isin(tr_all[:, 0], a)], tr_all[np.isin(tr_all[:, 0], b)]
ORIGIN = [45, 46]


def cols(drop):
    keep = [1, 3] + [c for c in range(6, 158) if c not in drop]
    return keep


def score(m, d, keep):
    hv1 = d[:, 6:18].astype(np.float64)
    raw = m.predict(d[:, keep], raw_score=True) + np.log(np.maximum(hv1, 1e-4))
    raw -= raw.max(1, keepdims=True)
    p = np.exp(raw) * (hv1 > 0); p /= p.sum(1, keepdims=True)
    y = d[:, 4].astype(int)
    nll = -np.log(np.maximum(p[np.arange(len(p)), y], 1e-9))
    base = -np.log(np.maximum((hv1 / hv1.sum(1, keepdims=True))[np.arange(len(p)), y], 1e-9))
    return round(float(base.mean() - nll.mean()), 4)


for name, drop in (("all features", []), ("no origin r,c", ORIGIN)):
    keep = cols(drop)
    hv1 = tr[:, 6:18].astype(np.float64)
    params = dict(objective="multiclass", num_class=12, learning_rate=.06, num_leaves=63, min_data_in_leaf=200,
                  lambda_l2=5., feature_fraction=.7, bagging_fraction=.7, bagging_freq=1, max_bin=63,
                  num_threads=10, deterministic=True, seed=11, verbosity=-1)
    m = lgb.train(params, lgb.Dataset(tr[:, keep], label=tr[:, 4].astype(int), init_score=np.log(np.maximum(hv1, 1e-4))),
                  num_boost_round=60)
    print(json.dumps(dict(model=name, rounds=60, gain_train=score(m, tr[:200000], keep),
                          gain_other_fit_games=score(m, other, keep), gain_dev=score(m, te, keep))), flush=True)

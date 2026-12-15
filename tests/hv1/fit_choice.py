"""Fit the public response law using finished self-play, then evaluate
held-out normalized probabilities of both the move and its mover rank."""
import json
import sys
from time import monotonic
import lightgbm as lgb
import numpy as np
from build import HERE, WORK, PLAN, digest
from fit import export


def train(tag, dest, rounds):
    start = monotonic()
    sample = WORK / f"{tag}.choice"
    data = np.memmap(sample, mode="r", dtype="<f4").reshape(-1, 46)
    valid = data[:, 2].astype(bool)
    y, density = data[~valid, 3:5].T.copy()
    w = y+density
    ds = lgb.Dataset(data[~valid, 6:], label=y/w, weight=w)
    params = dict(objective="cross_entropy", learning_rate=.095, num_leaves=15, max_depth=5,
                  min_data_in_leaf=90, min_sum_hessian_in_leaf=8., lambda_l2=4.,
                  max_bin=63, num_threads=6, force_col_wise=True, deterministic=True,
                  seed=PLAN["seed"], verbosity=-1)
    model = lgb.train(params, ds, num_boost_round=rounds)
    path = WORK / f"{dest}.model"
    export(model, path)
    meta = data[valid, :6]
    root, move = meta[:, :2].astype(int).T
    positive = meta[:, 3].astype(bool)
    true_root, true_move = root[positive], move[positive]
    prior = meta[:, 5].astype(float)
    z = np.bincount(root, prior)[true_root]
    if not (len(true_root) == len(np.unique(root)) and np.max(abs(z-1)) < 1e-5):
        raise ValueError("missing root probability or incorrect grouping")
    tables = []
    raw = model.predict(data[valid, 6:], raw_score=True, num_threads=6)
    for cutoff in (0., .0001, .0005, .002):
        logits = np.where(prior >= cutoff, np.clip(raw, -4, 4), 0.)
        for shrink in (0., .5, .85, 1.25):
            score = prior * np.exp(shrink*logits)
            total = np.bincount(root, score)[true_root]
            selected = np.bincount(move, score)[true_move]
            nll = -np.log(selected/total)
            rank = -np.log(score[positive]/selected)
            tables.append(dict(cutoff=cutoff, shrink=shrink,
                               evaluated=round(float((prior >= cutoff).sum()/len(total)), 2),
                               action=round(float(nll.mean()), 6), rank=round(float(rank.mean()), 6)))
    result = dict(schema=PLAN["schema"], data=digest(sample), model=digest(path), rows=len(data),
                  calibration=len(true_root), train=int(y.sum()), rounds=rounds, params=params,
                  script=digest(HERE/"fit_choice.py"), tables=tables,
                  versions=dict(lgb=lgb.__version__, numpy=np.__version__), seconds=monotonic()-start)
    with (WORK/f"{dest}.fit.json").open("x") as out:
        json.dump(result, out, indent=2)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    train(sys.argv[1], sys.argv[2], int(sys.argv[3]))

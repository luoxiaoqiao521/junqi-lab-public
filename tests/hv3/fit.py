"""Fit the HV3 belief: a LightGBM multiclass residual over HV1's root posterior (init score =
log HV1 row) on rows from tests/hv3/dump.cpp, evaluated on development-split games, exported for
belief.h. Prints aggregates only.
Usage: fit.py <dark> <rounds> <out.lgb> <out.bin>
  rows: data/derived/hv2/probe-train2-<dark>.f32 (fit) and probe-test2-<dark>.f32 (development)"""
import json
import os
import struct
import sys
from time import monotonic
import numpy as np
import lightgbm as lgb

W = "D:/junqi-lab/data/derived/hv2/"
C = 160
NAMES = ["flag", "mine_bomb", "engineer", "plat_batt", "reg_brig", "div_plus"]


def load(tag, dark):
    tag = os.environ.get("PROBE_TRAIN", "train") if tag == "train" else tag
    return np.fromfile(f"{W}probe-{tag}2-{dark}.f32", dtype="<f4").reshape(-1, C)


def category(r):
    return np.select([r == 0, r <= 2, r == 3, r <= 6, r <= 8], [0, 1, 2, 3, 4], 5)


def inputs(d):
    hv1 = d[:, 6:18].astype(np.float64)
    x = np.concatenate([d[:, 1:2], d[:, 3:4], d[:, 6:158]], axis=1)
    init = np.log(np.maximum(hv1, 1e-4))
    return x, init, hv1


def softmax_masked(raw, hv1):
    raw = raw - raw.max(axis=1, keepdims=True)
    p = np.exp(raw) * (hv1 > 0)
    return p / p.sum(axis=1, keepdims=True)


def project(d, p, iters=12):
    """Per seat and decision, rescale columns to HV1's expected rank counts (Sinkhorn)."""
    key = d[:, 0].astype(np.int64) * 10**6 + d[:, 1].astype(np.int64) * 10 + d[:, 158].astype(np.int64)
    order = np.argsort(key, kind="stable")
    k = key[order]
    cuts = np.flatnonzero(np.diff(k)) + 1
    out = p.copy()
    hv1 = d[:, 6:18].astype(np.float64)
    for g in np.split(order, cuts):
        q = out[g]
        target = hv1[g].sum(axis=0)
        for _ in range(iters):
            col = q.sum(axis=0)
            q = q * np.where(col > 0, target / np.maximum(col, 1e-12), 1.0)
            q = q / q.sum(axis=1, keepdims=True)
        out[g] = q
    return out


def report(d, probs):
    truth = d[:, 4].astype(int)
    cat = category(truth)
    phase = np.select([d[:, 1] < 60, d[:, 1] < 160], [0, 1], 2)
    rel = d[:, 3].astype(int)
    rows = []
    for name, p in probs.items():
        pt = p[np.arange(len(p)), truth]
        nll = -np.log(np.maximum(pt, 1e-9))
        conf_wrong = (p.max(axis=1) > .8) & (p.argmax(axis=1) != truth)
        for who in (1, 2):
            for c in range(6):
                for ph in range(3):
                    m = (rel == who) & (cat == c) & (phase == ph)
                    if m.sum() < 200:
                        continue
                    rows.append(dict(model=name, who=who, cat=NAMES[c], phase=ph, n=int(m.sum()),
                                     nll=round(float(nll[m].mean()), 4), p_true=round(float(pt[m].mean()), 4),
                                     conf_wrong=round(float(conf_wrong[m].mean()), 4)))
            m = rel == who
            if m.any():
                rows.append(dict(model=name, who=who, cat="all", phase=-1, n=int(m.sum()),
                                 nll=round(float(nll[m].mean()), 4), p_true=round(float(pt[m].mean()), 4),
                                 conf_wrong=round(float(conf_wrong[m].mean()), 4)))
    return rows

def flatten(tree, nodes):
    idx = len(nodes)
    nodes.append(None)
    if "leaf_value" in tree:
        nodes[idx] = (-1, 0, 0, tree["leaf_value"])
    else:
        if tree["decision_type"] != "<=" or tree["missing_type"] not in ("None", "NaN"):
            raise ValueError("unsupported split")
        left = flatten(tree["left_child"], nodes)
        right = flatten(tree["right_child"], nodes)
        nodes[idx] = (tree["split_feature"], left, right, tree["threshold"])
    return idx


def export(src, dst):
    model = lgb.Booster(model_file=src)
    dump = model.dump_model()
    nodes = []
    roots = [flatten(t["tree_structure"], nodes) for t in dump["tree_info"]]
    with open(dst, "xb") as f:
        f.write(struct.pack("<iiiii", 0x33564842, dump["num_class"], model.num_feature(), len(roots), len(nodes)))
        for r in roots:
            f.write(struct.pack("<i", r))
        for n in nodes:
            f.write(struct.pack("<iiid", *n))
    return len(roots), len(nodes)



def main():
    dark, rounds = int(sys.argv[1]), int(sys.argv[2])
    t0 = monotonic()
    tr, te = load("train", dark), load("test", dark)
    rng = np.random.default_rng(7)
    games = np.unique(tr[:, 0])
    val_games = set(rng.choice(games, size=len(games) // 10, replace=False).tolist())
    vmask = np.isin(tr[:, 0], list(val_games))
    fit = tr[~vmask]
    cap = int(os.environ.get('PROBE_CAP', '500000'))
    if len(fit) > cap:
        fit = fit[rng.choice(len(fit), cap, replace=False)]
    val = tr[vmask]
    xf, initf, _ = inputs(fit)
    xv, initv, _ = inputs(val)
    params = dict(objective="multiclass", num_class=12, learning_rate=.06, num_leaves=63, min_data_in_leaf=200,
                  lambda_l2=5., feature_fraction=.7, bagging_fraction=.7, bagging_freq=1, max_bin=63,
                  num_threads=6, deterministic=True, seed=11, verbosity=-1)
    yf, yv = fit[:, 4].astype(int), val[:, 4].astype(int)
    dtrain = lgb.Dataset(xf, label=yf, init_score=initf)
    dval = lgb.Dataset(xv, label=yv, init_score=initv, reference=dtrain)
    model = lgb.train(params, dtrain, num_boost_round=rounds, valid_sets=[dval],
                      callbacks=[lgb.early_stopping(30, verbose=False)])
    xt, initt, hv1t = inputs(te)
    raw = model.predict(xt, raw_score=True, num_iteration=model.best_iteration) + initt
    new = softmax_masked(raw, hv1t)
    proj = project(te, new)
    hv1n = hv1t / hv1t.sum(axis=1, keepdims=True)
    rows = report(te, {"hv1": hv1n, "new": new, "new_proj": proj})
    meta = dict(dark=dark, best_iteration=model.best_iteration, fit_rows=len(fit), test_rows=len(te),
                seconds=round(monotonic() - t0, 1))
    print(json.dumps(meta))
    for r in rows:
        print(json.dumps(r))
    gain = model.feature_importance("gain")
    top = np.argsort(gain)[::-1][:15]
    print(json.dumps(dict(top_features=[int(i) for i in top])))
    model.save_model(sys.argv[3], num_iteration=model.best_iteration)
    print(json.dumps(dict(exported=export(sys.argv[3], sys.argv[4]))))


if __name__ == "__main__":
    main()

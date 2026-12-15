"""Fit the HV2 flag-risk model on extracted fitting-split positions; print aggregate metrics only.
Usage: build/venv-train/Scripts/python.exe tests/hv2/fit.py <features.f32> <name> <kind: gbdt|mlp> [gamma]
Rows come in pairs (viewer's team, other team) for the same viewer and ply."""
import json
import struct
import sys
from pathlib import Path

import numpy as np

F = 37
COLS = F + 6
WORK = Path("data/derived/hv2")
MAGIC = 0x56325648


def load(path, gamma):
    a = np.fromfile(path, dtype=np.float32).reshape(-1, COLS)
    x = a[:, :F]
    plies, result, game = a[:, F], a[:, F+1], a[:, F+2].astype(np.int64)
    risk = np.where(plies < 1e5, gamma ** np.maximum(plies, 0), 0.0)
    win = (result + 1) / 2
    return x, risk, win, game


def folds(game, k=5):
    ids = np.unique(game)
    rng = np.random.default_rng(20261214)
    rng.shuffle(ids)
    part = {g: i % k for i, g in enumerate(ids)}
    return np.array([part[g] for g in game])


def xent(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def fit_gbdt(x, y, rounds=300):
    import lightgbm as lgb
    params = dict(objective="cross_entropy", learning_rate=0.05, num_leaves=15, min_data_in_leaf=400,
                  feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10.0,
                  verbose=-1, seed=7, num_threads=8, deterministic=True)
    return lgb.train(params, lgb.Dataset(x, label=y), num_boost_round=rounds)


def fit_mlp(x, y, hidden=16, epochs=12, seed=7):
    rng = np.random.default_rng(seed)
    mean, scale = x.mean(0), x.std(0) + 1e-6
    z = ((x - mean) / scale).astype(np.float64)
    w1 = rng.normal(0, 1 / np.sqrt(F), (hidden, F)); b1 = np.zeros(hidden)
    w2 = rng.normal(0, 1 / np.sqrt(hidden), hidden); b2 = np.log(y.mean() / (1 - y.mean()))
    params = [w1, b1, w2, np.array([b2])]
    m = [np.zeros_like(p) for p in params]; v = [np.zeros_like(p) for p in params]
    step, lr, l2 = 0, 3e-3, 1e-4
    for _ in range(epochs):
        order = rng.permutation(len(z))
        for start in range(0, len(z), 512):
            i = order[start:start+512]
            h = np.tanh(z[i] @ params[0].T + params[1])
            p = 1 / (1 + np.exp(-(h @ params[2] + params[3][0])))
            g = (p - y[i]) / len(i)
            dh = np.outer(g, params[2]) * (1 - h * h)
            grads = [dh.T @ z[i] + l2 * params[0], dh.sum(0), h.T @ g + l2 * params[2], np.array([g.sum()])]
            step += 1
            for j, (p_, g_) in enumerate(zip(params, grads)):
                m[j] = .9 * m[j] + .1 * g_; v[j] = .999 * v[j] + .001 * g_ * g_
                p_ -= lr * (m[j] / (1 - .9 ** step)) / (np.sqrt(v[j] / (1 - .999 ** step)) + 1e-8)
    return dict(mean=mean, scale=scale, w1=params[0], b1=params[1], w2=params[2], b2=params[3][0])


def mlp_logit(model, x):
    z = (x - model["mean"]) / model["scale"]
    return np.tanh(z @ model["w1"].T + model["b1"]) @ model["w2"] + model["b2"]


def predict(kind, model, x):
    raw = model.predict(x, raw_score=True) if kind == "gbdt" else mlp_logit(model, x)
    return 1 / (1 + np.exp(-np.clip(raw, -12, 12)))


def logistic(cols, y, iters=50):
    """Newton fit of y ~ sigmoid(cols @ b); returns b and mean cross-entropy."""
    b = np.zeros(cols.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(cols @ b, -30, 30)))
        hess = cols.T @ (cols * (p * (1 - p))[:, None]) + 1e-6 * np.eye(cols.shape[1])
        b -= np.linalg.solve(hess, cols.T @ (p - y))
    return b, xent(1 / (1 + np.exp(-cols @ b)), y)


def export(kind, model, name):
    out = bytearray(struct.pack("<iii", MAGIC, 1 if kind == "gbdt" else 2, F))
    if kind == "gbdt":
        trees = model.dump_model()["tree_info"]
        roots, nodes = [], []

        def walk(t):
            index = len(nodes)
            nodes.append(None)
            if "leaf_value" in t:
                nodes[index] = (-1, 0, 0, float(t["leaf_value"]))
                return index
            assert t["decision_type"] == "<=" and not t.get("default_left") is None
            left = walk(t["left_child"]); right = walk(t["right_child"])
            nodes[index] = (int(t["split_feature"]), left, right, float(t["threshold"]))
            return index
        for t in trees:
            roots.append(walk(t["tree_structure"]))
        out += struct.pack("<ii", len(roots), len(nodes))
        out += struct.pack(f"<{len(roots)}i", *roots)
        for f_, l_, r_, v_ in nodes:
            out += struct.pack("<iiid", f_, l_, r_, v_)
        out += struct.pack("<d", 0.0)
    else:
        hidden = len(model["b1"])
        out += struct.pack("<i", hidden)
        for key in ("mean", "scale", "w1", "b1", "w2"):
            arr = np.asarray(model[key], dtype=np.float64).ravel()
            out += struct.pack(f"<{arr.size}d", *arr)
        out += struct.pack("<d", float(model["b2"]))
    path = WORK / f"{name}.model"
    if path.exists():
        raise SystemExit("model exists; choose a new name")
    path.write_bytes(bytes(out))
    return path


def main(src, name, kind, gamma=0.93):
    x, risk, win, game = load(src, float(gamma))
    fold = folds(game)
    oof = np.zeros(len(x))
    for k in range(5):
        train, test = fold != k, fold == k
        model = fit_gbdt(x[train], risk[train]) if kind == "gbdt" else fit_mlp(x[train], risk[train])
        oof[test] = predict(kind, model, x[test])
    base = np.full(len(x), risk.mean())
    us, them = oof[0::2], oof[1::2]
    hand = x[0::2, 2*16+3].astype(np.float64) / 10
    w = win[0::2]
    one = np.ones_like(hand)
    b_hand, ce_hand = logistic(np.c_[one, hand], w)
    b_both, ce_both = logistic(np.c_[one, hand, them - us], w)
    near = risk[0::2] > 0.93 ** 30
    report = dict(rows=len(x), games=int(len(np.unique(game))), kind=kind, gamma=float(gamma),
                  risk_xent_oof=round(xent(oof, risk), 5), risk_xent_constant=round(xent(base, risk), 5),
                  win_xent_hand=round(ce_hand, 5), win_xent_hand_plus_risk=round(ce_both, 5),
                  win_gain_pct=round(100 * (ce_hand - ce_both) / ce_hand, 2),
                  win_gain_pct_near_loss=round(100 * (logistic(np.c_[one, hand][near], w[near])[1] -
                                                     logistic(np.c_[one, hand, them - us][near], w[near])[1]) /
                                               logistic(np.c_[one, hand][near], w[near])[1], 2),
                  beta_hand=round(float(b_both[1]) / 10, 6), beta_risk=round(float(b_both[2]), 4),
                  lambda_cal=round(float(b_both[2] / (b_both[1] / 10)), 3))
    final = fit_gbdt(x, risk) if kind == "gbdt" else fit_mlp(x, risk)
    report["model"] = str(export(kind, final, name))
    print(json.dumps(report))


if __name__ == "__main__":
    main(*sys.argv[1:])

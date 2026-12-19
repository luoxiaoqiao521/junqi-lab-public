"""BD1 bomb detector, offline: LightGBM on the `bombrows` table (tests/fw1/arena.cpp), 5 folds split by game.

usage (always under cpu_lock, JUNQI_EV_ROW=BD1):
  python tests/bdet/fit.py eval   <rows.f32> <out.json>            out-of-fold metrics (aggregates only)
  python tests/bdet/fit.py export <rows.f32> <name> <train> <below>  model, train = all | library, games < below
Rows: 64 float32 columns (see arena.cpp bomb_rows_game). Features = columns 0-58; label 59; game 60; source 61
(1 library, 2 chooser); phase 62. Gate rows: library-deal games only (chooser games reuse 89 fixed layouts).
Baseline = B7's own p(bomb) (column 2). Half-way oracle = (p + y) / 2 on the same rows.
Outputs carry aggregates only; the rows and models stay local (data/derived).
"""
import json
import struct
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
from scipy.stats import rankdata

COLS, F = 64, 59
LABEL, GAME, SOURCE, PHASE = 59, 60, 61, 62
BOMB = 2
NEAR, PLY = 48, 52
PARAMS = dict(objective="binary", learning_rate=0.08, num_leaves=127, min_data_in_leaf=400, feature_fraction=0.8,
              bagging_fraction=0.7, bagging_freq=1, lambda_l2=1.0, verbose=-1, seed=20261218, num_threads=0)
ROUNDS = 400
MAGIC = 0x56325648
NAMES = ([f"l3_{k}" for k in range(12)] + [f"l2_{k}" for k in range(12)] + [f"l0_{k}" for k in range(12)] +
         ["zone", "r", "c", "kind", "rail", "origin_r", "origin_c", "moves", "since_move", "moved", "attacks",
          "held", "d_top", "n_top2", "d_owner_hq", "d_own_hq", "ply", "side", "owner_flag_public", "owner_hidden",
          "owner_on", "owner_mutual", "d_mine"])
assert len(NAMES) == F


def load(path):
    x = np.fromfile(path, dtype=np.float32)
    assert x.size % COLS == 0
    return x.reshape(-1, COLS)


def folds(game, k=5, seed=20261218):
    g = np.unique(game)
    perm = np.random.default_rng(seed).permutation(len(g))
    fold_of = dict(zip(g[perm], np.arange(len(g)) % k))
    return np.vectorize(fold_of.get)(game)


def metrics(p, y):
    p = np.clip(p.astype(np.float64), 1e-6, 1 - 1e-6)
    ll = -(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()
    brier = ((p - y) ** 2).mean()
    pos = y.sum()
    neg = len(y) - pos
    auc = (rankdata(p)[y == 1].sum() - pos * (pos + 1) / 2) / max(pos * neg, 1) if pos and neg else float("nan")
    return dict(n=int(len(y)), bombs=int(pos), ll=round(float(ll), 5), brier=round(float(brier), 5),
                auc=round(float(auc), 4))


def report(x, preds, mask):
    y = x[:, LABEL].astype(np.float64)
    base = x[:, BOMB].astype(np.float64)
    half = 0.5 * (base + y)
    subsets = {"overall": np.ones(len(x), bool), "ply<40": x[:, PLY] < 40, "near_top<=2": x[:, NEAR] <= 2}
    subsets["both"] = subsets["ply<40"] & subsets["near_top<=2"]
    for ph in range(4):
        subsets[f"phase{ph}"] = x[:, PHASE] == ph
    out = {}
    for name, m in subsets.items():
        m = m & mask
        if not m.any():
            continue
        cell = {"b7": metrics(base[m], y[m]), "half": metrics(half[m], y[m])}
        for k, p in preds.items():
            cell[k] = metrics(p[m], y[m])
            gap = cell["b7"]["ll"] - cell["half"]["ll"]
            cell[k]["frac_of_half"] = round((cell["b7"]["ll"] - cell[k]["ll"]) / gap, 4) if gap > 0 else None
        out[name] = cell
    return out


def train(x, rows, rounds=ROUNDS):
    d = lgb.Dataset(x[rows, :F], label=x[rows, LABEL], free_raw_data=True)
    return lgb.train(PARAMS, d, num_boost_round=rounds)


def evaluate(path, out_path):
    t0 = time.time()
    x = load(path)
    fold = folds(x[:, GAME].astype(np.int64))
    lib = x[:, SOURCE] == 1
    preds = {"all": np.zeros(len(x)), "lib": np.full(len(x), np.nan)}
    gain = np.zeros(F)
    for k in range(5):
        test = fold == k
        m = train(x, ~test)
        preds["all"][test] = m.predict(x[test, :F])
        gain += m.feature_importance("gain")
        m = train(x, ~test & lib)
        preds["lib"][test & lib] = m.predict(x[test & lib, :F])
        print(json.dumps(dict(fold=k, seconds=round(time.time() - t0))), flush=True)
    res = dict(rows=int(len(x)), games=int(len(np.unique(x[:, GAME]))), params=PARAMS, rounds=ROUNDS,
               library=report(x, {"all": preds["all"], "lib": preds["lib"]}, lib),
               chooser=report(x, {"all": preds["all"]}, ~lib),
               gain_top=sorted(zip(NAMES, (gain / gain.sum()).round(4).tolist()), key=lambda t: -t[1])[:20],
               seconds=round(time.time() - t0))
    Path(out_path).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res["library"]["both"]))


def export(path, name, which, below):
    x = load(path)
    rows = np.ones(len(x), bool) if which == "all" else x[:, SOURCE] == 1
    rows &= x[:, GAME] < int(below)
    model = train(x, rows)
    out = bytearray(struct.pack("<iii", MAGIC, 1, F))
    roots, nodes = [], []

    def walk(t):
        index = len(nodes)
        nodes.append(None)
        if "leaf_value" in t:
            nodes[index] = (-1, 0, 0, float(t["leaf_value"]))
            return index
        assert t["decision_type"] == "<=" and t.get("default_left") is not None
        left = walk(t["left_child"])
        right = walk(t["right_child"])
        nodes[index] = (int(t["split_feature"]), left, right, float(t["threshold"]))
        return index
    for t in model.dump_model()["tree_info"]:
        roots.append(walk(t["tree_structure"]))
    out += struct.pack("<ii", len(roots), len(nodes))
    out += struct.pack(f"<{len(roots)}i", *roots)
    for f_, l_, r_, v_ in nodes:
        out += struct.pack("<iiid", f_, l_, r_, v_)
    out += struct.pack("<d", 0.0)
    dest = Path("D:/junqi-lab/data/derived/bdet") / f"{name}.model"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise SystemExit("model exists; choose a new name")
    dest.write_bytes(bytes(out))
    # Self-check: the exported trees reproduce LightGBM's raw score on a sample.
    sample = x[np.random.default_rng(1).choice(len(x), 20000, replace=False), :F]
    raw = model.predict(sample, raw_score=True)
    mine = tree_logit(bytes(out), sample)
    print(json.dumps(dict(model=str(dest), trees=len(roots), nodes=len(nodes), max_abs_diff=float(np.abs(raw - mine).max()))))


def tree_logit(b, x):
    magic, kind, cols = struct.unpack_from("<iii", b, 0)
    assert magic == MAGIC and kind == 1 and cols == F
    off = 12
    trees, count = struct.unpack_from("<ii", b, off); off += 8
    roots = np.array(struct.unpack_from(f"<{trees}i", b, off)); off += 4 * trees
    nodes = np.frombuffer(b, dtype=np.dtype([("f", "<i4"), ("l", "<i4"), ("r", "<i4"), ("v", "<f8")]), count=count,
                          offset=off)
    off += 20 * count
    bias, = struct.unpack_from("<d", b, off)
    feat, left, right, val = (nodes["f"].astype(np.int64), nodes["l"].astype(np.int64), nodes["r"].astype(np.int64),
                              nodes["v"])
    total = np.full(len(x), bias)
    rows = np.arange(len(x))
    for r in roots:
        at = np.full(len(x), r)
        while True:
            f = feat[at]
            inner = f >= 0
            if not inner.any():
                break
            xi = x[rows[inner], f[inner]].astype(np.float64)
            at[inner] = np.where(xi <= val[at[inner]], left[at[inner]], right[at[inner]])
        total += val[at]
    return total


if __name__ == "__main__":
    if sys.argv[1] == "eval":
        evaluate(*sys.argv[2:4])
    elif sys.argv[1] == "export":
        export(*sys.argv[2:6])
    else:
        raise SystemExit(__doc__)

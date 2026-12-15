"""Residual density-ratio model on completed engine games. No board or rule code."""
import json
import struct
import sys
from time import monotonic
import lightgbm as lgb
import numpy as np
from build import WORK, HERE, digest, PLAN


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


def export(model, path):
    nodes = []
    roots = [flatten(tree["tree_structure"], nodes) for tree in model.dump_model()["tree_info"]]
    with path.open("xb") as f:
        f.write(struct.pack("<iiii", 0x48563131, model.num_feature(), len(roots), len(nodes)))
        for index in roots:
            f.write(struct.pack("<i", index))
        for node in nodes:
            f.write(struct.pack("<iiid", *node))


def fit(tag, dest, rounds, columns):
    start = monotonic()
    file = WORK / (tag + ".features")
    data = np.fromfile(file, dtype="<f4").reshape(-1, 58)
    if columns not in (42, 54):
        raise ValueError("unknown input width")
    group, valid, y, kind = data[:, :4].T
    features, prior = data[:, 4:4+columns], data[:, 8]
    hold = valid.astype(bool)
    # Positive draws have density P(true rank|features), negatives have
    # density B. Their log odds estimate the desired log likelihood ratio.
    w = y + prior
    samples = lgb.Dataset(features[~hold].copy(), label=(y/w)[~hold], weight=w[~hold])
    params = dict(objective="cross_entropy", learning_rate=.08, num_leaves=23,
                  max_depth=6, min_data_in_leaf=140, min_sum_hessian_in_leaf=10.,
                  lambda_l2=4., max_bin=63, num_threads=6, force_col_wise=True,
                  deterministic=True, seed=PLAN["seed"], verbosity=-1)
    model = lgb.train(params, samples, num_boost_round=rounds)
    out = WORK / (dest+".model")
    export(model, out)
    raw = model.predict(features[hold].copy(), raw_score=True, num_threads=6)
    ids = group[hold].astype(int)
    truth = y[hold].astype(bool)
    target = kind[hold][truth].astype(int)
    actual = ids[truth]
    if len(np.unique(ids)) != len(actual) or not np.all(np.diff(actual) > 0):
        raise ValueError("must have one truth per group")
    tables = {}
    for shrink in [0., .5, .85, 1., 1.25]:
        weights = prior[hold] * np.exp(shrink*np.clip(raw, -5, 5))
        z = np.bincount(ids, weights)
        loss = -np.log(weights[truth]/z[actual])
        tables[shrink] = [dict(n=int(m.sum()), nll=round(float(loss[m].mean()), 6))
                          for m in [target >= 0, target >= 2, target == 3, target == 2, target == 1]]
    summary = dict(schema=PLAN["schema"], features=digest(file), model=digest(out), params=params,
                   code=digest(HERE/"fit.py"), rounds=rounds, rows=len(data),
                   groups=int(y.sum()), held=len(actual), nll=tables,
                   versions=dict(lgb=lgb.__version__, numpy=np.__version__), seconds=monotonic()-start)
    with (WORK/(dest+".fit.json")).open("x") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    fit(sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))

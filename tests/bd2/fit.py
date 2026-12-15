"""Residual multiclass logits on fixed B library margins. Labels never enter predict()."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
import lightgbm as lgb
import numpy as np

from bridge import CLASSES, FIELDS, HEADS, OUT
from intake import require, digest

WORKERS = 6
ROUNDS = 40
PARAMS = dict(objective="multiclass", learning_rate=.08, num_leaves=15, max_bin=63, min_data_in_leaf=90,
              lambda_l2=8., deterministic=True, force_col_wise=True, num_threads=WORKERS, seed=20261216,
              verbosity=-1, boost_from_average=False)


def chunks(iterable, size=16):
    for i in range(0, len(iterable), size):
        yield iterable[i:i+size]


def limit(start):
    require(perf_counter()-start < 1100, "compute block limit")


def margins(features, k):
    base = features[:, :k].astype(np.float64)
    require(np.allclose(base.sum(axis=1), 1, atol=1e-6) and np.min(base) >= 0, "bad B probabilities")
    return np.log(base, out=np.full_like(base, -np.inf), where=base > 0)


def normalize(logits, temperature):
    z = (logits-logits.max(axis=1, keepdims=True))/temperature
    p = np.exp(z)
    return np.ascontiguousarray(p/p.sum(axis=1, keepdims=True))


def training_rows(native, games, start):
    rows = [[] for _ in HEADS]
    weights = [[] for _ in HEADS]
    with ThreadPoolExecutor(WORKERS) as pool:
        for group in chunks(games):
            limit(start)
            for game in pool.map(native.extract, group):
                for h, r in enumerate(game.rows):
                    if len(r):
                        # Keep every contact and one in eight background examples in
                        # stream order. Score and project ALL hidden pieces at inference.
                        if h == 1:
                            r = r[(r[:, 3] != 0) | (np.arange(len(r)) % 8 == 0)]
                        rows[h].append(r.copy())
                        weights[h].append(np.full(len(r), 1/len(r)))
                game.close()
    return rows, weights


def train(native, games, stage, start):
    t = perf_counter()
    rows, weights = training_rows(native, games, start)
    timings = {"extraction": perf_counter()-t}
    models, records = [], {}
    for h, (name, k) in enumerate(zip(HEADS, CLASSES, strict=True)):
        limit(start)
        t = perf_counter()
        data, w = np.vstack(rows[h]), np.concatenate(weights[h])
        rows[h].clear()
        features = np.ascontiguousarray(data[:, FIELDS:])
        labels = data[:, 0].astype(np.int32)
        base = margins(features, k)
        require(np.isfinite(base[np.arange(len(labels)), labels]).all(), "impossible training label")
        # LightGBM's training scores must be finite. Prediction reapplies exact zeros.
        ds = lgb.Dataset(features, label=labels, weight=w/w.mean(), init_score=np.maximum(-100., base))
        model = lgb.train(dict(PARAMS, num_class=k), ds, num_boost_round=ROUNDS)
        models.append(model)
        path = OUT / f"{stage}-{name}.txt"
        model.save_model(str(path))
        records[name] = dict(rows=len(labels), columns=features.shape[1], sha256=digest(path))
        timings[name] = perf_counter()-t
        del ds, features, labels, base, data, w
    return models, dict(heads=records, train_games=len(games), seconds=timings, params=PARAMS, rounds=ROUNDS)


def logits(model, features, k):
    base = margins(features, k)
    residual = model.predict(features, raw_score=True, num_threads=WORKERS)
    require(residual.shape == base.shape and np.isfinite(residual).all(), "residual shape")
    return base+residual


def batch_logits(games, models):
    result = [[] for _ in games]
    for h, (model, k) in enumerate(zip(models, CLASSES, strict=True)):
        counts = [len(game.rows[h]) for game in games]
        require(sum(counts) > 0, "empty batch")
        x = np.vstack([g.rows[h][:, FIELDS:] for g in games if len(g.rows[h])])
        scores = logits(model, x, k)
        for example, z in zip(result, np.split(scores, np.cumsum(counts)[:-1]), strict=True):
            example.append(z)
    return result


def selected(r, h):
    if h == 0:
        return np.ones(len(r), dtype=bool)
    return (r[:, 2] != 2) & ((r[:, 3] != 0) if h == 1 else True)


def calibrate(native, games, models, start):
    # One shared temperature per head, minimizing game-weighted validation NLL.
    # The piece objective is evaluated after the same stock projection used at test time.
    grid = np.exp(np.linspace(np.log(.65), np.log(1.8), 17)).tolist()+[1.]
    losses = np.zeros((len(grid), 3))
    support = np.zeros(3)
    with ThreadPoolExecutor(WORKERS) as pool:
        for group in chunks(games):
            limit(start)
            batches = list(pool.map(native.extract, group))
            scores = batch_logits(batches, models)
            for j, t in enumerate(grid):
                ps = [[normalize(z, t) for z in one] for one in scores]
                list(pool.map(lambda pair: pair[0].project(pair[1], 0), zip(batches, ps)))
                for batch, pred in zip(batches, ps, strict=True):
                    for h, (r, p) in enumerate(zip(batch.rows, pred, strict=True)):
                        if not len(r):
                            continue
                        keep = selected(r, h)
                        if keep.any():
                            losses[j, h] -= np.log(p[keep, r[keep, 0].astype(int)]).mean()
                            support[h] += j == 0
            for batch in batches:
                batch.close()
    require(np.isfinite(losses).all() and (support > 0).all(), "calibration loss")
    return dict(temperatures=[grid[j] for j in losses.argmin(axis=0)], grid=grid,
                loss_by_temperature=(losses/support).tolist(), games=support.tolist())


def load(stage, meta):
    models = []
    for name in HEADS:
        path = OUT / f"{stage}-{name}.txt"
        require(digest(path) == meta["heads"][name]["sha256"], "model digest")
        models.append(lgb.Booster(model_file=str(path)))
    return models


def isolation(native, models, temperatures):
    games = [native.extract(mode=mode, fixture=i) for mode in range(2) for i in range(32)]
    scores = batch_logits(games, models)
    output = []
    for game, z in zip(games, scores, strict=True):
        p = [normalize(a, t) for a, t in zip(z, temperatures, strict=True)]
        game.project(p, 0)
        output.append(p)
    for i in range(0, len(games), 2):
        a, b = games[i:i+2]
        require(a.rows[0][0, 0] != b.rows[0][0, 0], "fixture target unchanged")
        for h in range(3):
            require(np.array_equal(a.rows[h][:, FIELDS:], b.rows[h][:, FIELDS:]), "feature leak")
            require(len(output[i][h]) and np.array_equal(output[i][h], output[i+1][h]), "prediction leak")
        a.close()
        b.close()
    return {name: 32 for name in HEADS}

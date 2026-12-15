"""Fit top-vs-rest maps on development games. Inference consumes probabilities only."""
from collections import defaultdict
import numpy as np
from scipy.optimize import isotonic_regression, minimize_scalar
from scipy.special import expit, logit

from bridge import CLASSES, FIELDS, HEADS
from development import BOMB, batches
from fit import selected
from intake import require


def controls():
    p = np.array([[.1, .2, .7], [.1, .1, .8], [.8, .2, 0.], [0., 0., 1.]])
    require(list(bands(1, p)[2]) == [0, 2, 3, 2], "high boundary")
    key = ("dark", 1, 2)
    q = transform("dark", 1, p, {key: dict(scale=2.)})
    require(np.allclose(q.sum(axis=1), 1.) and np.array_equal(q[[0, 2, 3]], p[[0, 2, 3]]) and
            np.isclose(q[1, 2], 16/17), "calibration support")
    x = np.array([.2, .2, .5, .7, .8])
    _, iso = candidates(x, np.array([0., 1., 0., 1., 1.]))
    require(np.allclose(apply(iso, x)[:3], 1/3) and apply(iso, x)[-1] < 1, "tied PAV")
    require(np.isclose(ece(np.array([.75, .85]), np.array([1., 0.])), .55), "ECE bins")


def bands(h, p):
    top = p.argmax(axis=1)
    confidence = p[np.arange(len(p)), top]
    band = (confidence > .7).astype(int)
    if h != 2:
        band[(confidence > .7) & (top == (4 if h == 0 else BOMB))] = 2
        band[(confidence > .7) & (top == (5 if h == 0 else 0))] = 3
    return top, confidence, band


def ece(p, y):
    bins = np.minimum(9, (p*10).astype(int))
    return float(np.abs(np.bincount(bins, weights=p-y)).sum()/len(p))


def candidates(x, y):
    z = logit(x)
    def loss(scale):
        return np.logaddexp(0., (1-2*y)*scale*z).sum()
    opt = minimize_scalar(loss, bounds=(.25, 4.), method="bounded")
    require(opt.success, "temperature")
    # Combine ties before weighted pool-adjacent-violators regression.
    values, inverse, n = np.unique(x, return_inverse=True, return_counts=True)
    fitted = isotonic_regression(np.bincount(inverse, weights=y)/n, weights=n)
    return dict(scale=float(opt.x)), dict(x=values.tolist(), y=fitted.x.tolist())


def apply(mapping, x):
    if "scale" in mapping:
        result = expit(logit(x)*mapping["scale"])
    else:
        result = np.interp(x, mapping["x"], mapping["y"])
    return np.clip(result, 1e-6, 1-1e-6)


def choose(rows):
    game, x, y = np.vstack(rows).T
    cv = np.empty((2, len(x)))
    for fold in range(5):
        kept = game % 5 == fold
        if not kept.any():
            continue
        if kept.all():
            cv[:, kept] = x[kept]
            continue
        for j, candidate in enumerate(candidates(x[~kept], y[~kept])):
            cv[j, kept] = apply(candidate, x[kept])
    t, i = (ece(p, y) for p in cv)
    use_iso = t-i > .005
    info = dict(n=len(x), games=len(np.unique(game)), temperature_ece=t, isotonic_ece=i,
                method="isotonic" if use_iso else "temperature")
    return candidates(x, y)[int(use_iso)], info


def fit_maps(native, models, temperatures, games, start):
    groups = defaultdict(list)
    for index, (batch, ps) in enumerate(batches(native, models, temperatures, games, start)):
        for h, (p, rows) in enumerate(zip(ps, batch.rows, strict=True)):
            if not len(p):
                continue
            top, c, band = bands(h, p)
            keep = selected(rows, h) & (c < 1.)
            for b in np.unique(band[keep]):
                take = keep & (band == b)
                groups[batch.mode, h, int(b)].append(np.column_stack(
                    [np.full(take.sum(), index), c[take], top[take] == rows[take, 0]]))
    maps, report = {}, {}
    for key, rows in sorted(groups.items()):
        mode, h, b = key
        maps[key], report[f"{mode}/{HEADS[h]}/{b}"] = choose(rows)
    return maps, report


def transform(mode, h, p, maps):
    if not len(p):
        return p.copy()
    top, c, band = bands(h, p)
    result = p.copy()
    for b in range(4):
        mapping = maps.get((mode, h, b))
        if not mapping:
            continue
        take = (band == b) & (c < 1.)
        j = top[take]
        q = apply(mapping, c[take])
        rest = p[take].copy()
        rest[np.arange(len(j)), j] = 0.
        rest *= ((1-q)/rest.sum(axis=1))[:, None]
        rest[np.arange(len(j)), j] = q
        result[take] = rest
    return result


def calibrated(batch, ps, maps):
    result = [transform(batch.mode, h, p, maps) for h, p in enumerate(ps)]
    batch.project(result, 0)
    for p, q in zip(ps, result, strict=True):
        require(np.allclose(q.sum(axis=1), 1.) and (q[p == 0] == 0).all(), "support")
    return result


def mixture(batch, ps, alpha):
    result = []
    for p, rows, k in zip(ps, batch.rows, CLASSES, strict=True):
        if not len(p):
            result.append(p.copy())
            continue
        base = rows[:, FIELDS:FIELDS+k].astype(np.float64)
        base /= base.sum(axis=1, keepdims=True)
        result.append(np.ascontiguousarray((1-alpha)*p+alpha*base))
    return result

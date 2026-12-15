"""Score using BD1's exact counters. Engine shrinkage is a descriptive, in-sample fit."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
import numpy as np

from bridge import CLASSES, FIELDS, HEADS
from fit import batch_logits, chunks, limit, normalize, selected, WORKERS
from intake import require
from metrics import summarize

DRAWS = 64
ENGINE_FIRST = 62026001
ENGINE_N = 300


def paired_probabilities(batch, ps):
    rows = []
    for h, (r, k, p) in enumerate(zip(batch.rows, CLASSES, ps, strict=True)):
        if not len(r):
            rows.append(np.empty((0, 2)))
            continue
        keep = selected(r, h)
        y = r[keep, 0].astype(int)
        base = r[keep, FIELDS:FIELDS+k].astype(np.float64)
        base /= base.sum(axis=1, keepdims=True)
        rows.append(np.column_stack([base[np.arange(len(y)), y], p[keep, y]]))
    return rows


def shrink(pairs, n):
    require(len(pairs) <= n and np.min(pairs) > 0, "transfer support")
    base, learned = pairs.T
    delta = base-learned
    lo, hi = 0., 1.
    for _ in range(48):
        mid = (lo+hi)/2
        if np.sum(delta/((1-mid)*learned+mid*base)) > 0:
            lo = mid
        else:
            hi = mid
    alpha = (lo+hi)/2
    if np.sum(delta/learned) <= 0:
        alpha = 0.
    elif np.sum(delta/base) >= 0:
        alpha = 1.
    loss = lambda p: float(-np.log(p).sum()/n)
    return dict(alpha=alpha, n=n, learned=loss(learned), B=loss(base), minimum=loss((1-alpha)*learned+alpha*base))


def transfer_summary(groups, pairs):
    totals = groups["dark"].sum(axis=(0, 1))
    result = {}
    for h, (name, indices) in enumerate(zip((*HEADS, "overall"), ([0], [1, 3], [4, 6], [16]), strict=True)):
        n = int(totals[5, indices, 0].sum())
        data = np.vstack(pairs[h]) if h < 3 else np.vstack([np.vstack(x) for x in pairs])
        result[name] = s = shrink(data, n)
        for arm, key in [(5, "learned"), (3, "B")]:
            require(abs(s[key]-totals[arm, indices, 1].sum()/n) < 1e-6, "transfer denominator")
    return result


def importance(stats):
    groups, fallback, valid, empty, ess, n, f, fs, m, ms, nh, delta = stats
    require(groups > empty and n > 0 and nh > 0, "no valid sampled assignments")
    return dict(draws=DRAWS, groups=int(groups), ipf_fallback=int(fallback), valid=int(valid),
                no_valid=int(empty), mean_ess=ess/(groups-empty), enemy_endpoints=int(n),
                flag=[f/n, fs/n], commander=[m/n, ms/n], headquarters_n=int(nh), headquarters_delta=delta/nh)


def one(batch, z, temperatures, transfer):
    p = [normalize(a, t) for a, t in zip(z, temperatures, strict=True)]
    stats = batch.project(p, DRAWS)
    for h, prob in enumerate(p):
        if not len(prob):
            continue
        base = batch.rows[h][:, FIELDS:FIELDS+CLASSES[h]]
        require((prob[base == 0] == 0).all() and np.allclose(prob.sum(axis=1), 1.), "rank support")
    cells = batch.score(p)
    pairs = paired_probabilities(batch, p) if transfer else None
    batch.close()
    return batch.mode, cells, stats, pairs


def evaluate(native, games, models, temperatures, start, transfer=False):
    by_mode, stats, pairs = {}, np.zeros(12), [[] for _ in HEADS]
    extract = (lambda seed: native.extract(seed=seed)) if transfer else native.extract
    begin = perf_counter()
    with ThreadPoolExecutor(WORKERS) as pool:
        for group in chunks(games, 12):
            limit(start)
            batches = list(pool.map(extract, group))
            logs = batch_logits(batches, models)
            jobs = [pool.submit(one, b, z, temperatures, transfer) for b, z in zip(batches, logs, strict=True)]
            for job in jobs:
                mode, cells, sample, probs = job.result()
                by_mode.setdefault(mode, []).append(cells)
                stats += sample
                if transfer:
                    for h, item in enumerate(probs):
                        pairs[h].append(item)
            if transfer:
                print("engine games", len(by_mode["dark"]), "seconds", round(perf_counter()-begin, 2), flush=True)
    groups = {k: np.stack(v) for k, v in by_mode.items()}
    report = summarize(groups)
    report.update(importance=importance(stats), score_seconds=perf_counter()-begin)
    if transfer:
        report["shrinkage"] = transfer_summary(groups, pairs)
    return groups, report

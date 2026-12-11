"""Decision contrasts and layout-cluster inference for the offline SA audit."""

import numpy as np

TERMS = ("position", "combat", "quiet_clock", "concealment", "terminal", "defense",
         "counter", "repeat", "reply")
WEIGHTS = np.array([1.] * 8 + [.58])
LINEUPS = ("v3", "heuristic")
SEATS = ("own", "enemy-next", "partner", "enemy-previous", "no-contact")


def scores(legs, actor):
    winning_result = 1 + actor % 2
    return np.array([100. if result == winning_result else 50. if result >= 3 else 0.
                     for result, _, _ in legs])


def legs(candidate, lineup):
    return [candidate[lineup]] if lineup == "v3" else candidate[lineup]


def contrasts(games, lineup, subset="all"):
    x, final, y, layouts = [], [], [], []
    for game in games:
        for root in game["roots"]:
            base, *alternatives = root["candidates"]
            base_values = scores(legs(base, lineup), root["actor"])
            for candidate in alternatives:
                if (subset == "shortlist" and not candidate["in_shortlist"] or
                        subset == "quiet" and candidate["contact"] or subset == "contact" and not candidate["contact"]):
                    continue
                results = legs(candidate, lineup)
                delta = scores(results, root["actor"]) - base_values
                if subset in SEATS:
                    delta = delta[[leg[2] == SEATS.index(subset) for leg in results]]
                if not len(delta):
                    continue
                terms = WEIGHTS * (np.array(candidate["terms"]) - base["terms"])
                x.append(terms)
                final.append(candidate["static"] - base["static"] + terms[-1])
                y.append(delta.mean())
                layouts.append(game["family"])
    return np.asarray(x).reshape(-1, len(TERMS)), np.array(final), np.array(y), np.array(layouts)


def vif(matrix):
    if matrix.shape[1] < 2:
        return [1.] * matrix.shape[1]
    centered = matrix - matrix.mean(axis=0)
    out = []
    for i, col in enumerate(centered.T):
        others = np.delete(centered, i, axis=1)
        residual = col - others @ np.linalg.lstsq(others, col, rcond=None)[0]
        share = (residual @ residual) / (col @ col) if np.any(col) else 0.
        out.append(1 / share if share > 1e-12 else float("inf"))
    return out


def grouped(matrix, groups):
    return np.column_stack([matrix[:, group].sum(axis=1) for group in groups])


def collinearity(matrix, cfg):
    active = np.flatnonzero(matrix.std(axis=0) > 1e-10).tolist()
    groups = [[i] for i in active]
    corr = np.atleast_2d(np.corrcoef(matrix[:, active], rowvar=False)) if active else np.empty((0, 0))
    initial_vif = vif(matrix[:, active])
    while len(groups) > 1:
        design = grouped(matrix, groups)
        r = np.nan_to_num(np.abs(np.corrcoef(design, rowvar=False)), nan=0.)
        checks = vif(design)
        flagged = [(r[i, j], i, j) for i in range(len(groups)) for j in range(i+1, len(groups))
                   if r[i, j] > cfg["max_correlation"] or max(checks[i], checks[j]) > cfg["max_vif"]]
        if not flagged:
            break
        _, i, j = max(flagged)
        groups[i] = sorted(groups[i] + groups.pop(j))
    return dict(groups=groups, unavailable=[term for i, term in enumerate(TERMS) if i not in active],
                active=[TERMS[i] for i in active], correlation=corr.tolist(),
                vif=[v if np.isfinite(v) else None for v in initial_vif])


def label(group):
    return "+".join(TERMS[i] for i in group)


def fit(data, groups, cfg, *, intervals=True):
    x, final, y, layout = data
    clusters, inverse = np.unique(layout, return_inverse=True)
    result = dict(pairs=len(y), layouts=len(clusters), mean_pp=float(y.mean()) if len(y) else None,
                  lambda_pp=None, lambda_ci=None, terms={})
    if not groups or len(clusters) <= len(groups) or not np.any(final):
        return result
    matrix = grouped(x, groups)
    used = np.flatnonzero(matrix.std(axis=0) > 1e-10)
    if not len(used):
        return result
    matrix = matrix[:, used]
    norms = np.sqrt(np.mean(matrix**2, axis=0))
    matrix /= norms
    design = np.column_stack([matrix, final, y])
    cross = np.stack([design[inverse == i].T @ design[inverse == i] for i in range(len(clusters))])

    def estimate(gram):
        g, b = gram[:-2, :-2], gram[:-2, -1]
        beta, _, rank, _ = np.linalg.lstsq(g, b, rcond=1e-10)
        lam = gram[-2, -1] / gram[-2, -2] if gram[-2, -2] > 0 else 0.
        if rank == len(b) and abs(lam) > 1e-12:
            return beta/norms/lam, lam
        return None

    point = estimate(cross.sum(axis=0))
    if point is None:
        return result
    rho, lam = point
    result["lambda_pp"] = float(lam)
    draws = []
    if intervals:
        rng = np.random.default_rng(cfg["bootstrap_seed"])
        counts = rng.multinomial(len(cross), np.full(len(cross), 1/len(cross)), cfg["bootstrap_repeats"])
        draws = [draw for gram in (counts @ cross.reshape(len(cross), -1)) if
                 (draw := estimate(gram.reshape(cross.shape[1:]))) is not None]
    alpha = cfg["alpha"]
    valid = intervals and len(draws) >= .95 * cfg["bootstrap_repeats"]
    result["valid_bootstrap"] = len(draws)
    if valid:
        result["lambda_ci"] = np.quantile([draw[1] for draw in draws], [alpha/2, 1-alpha/2]).tolist()
        lo, hi = result["lambda_ci"]
        valid = lo * hi > 0
    for j, i in enumerate(used):
        group = groups[i]
        term = dict(rho=float(rho[j]), beta=float(rho[j]*lam*(WEIGHTS[group[0]] if len(group)==1 else 1.)),
                    weight=float(WEIGHTS[group[0]]) if len(group)==1 else None, interval=None, p=None, se=None)
        if valid:
            sample = np.array([draw[0][j] for draw in draws])
            term["interval"] = np.quantile(sample, [alpha/2, 1-alpha/2]).tolist()
            term["se"] = float(sample.std(ddof=1))
            term["p"] = float((1 + np.count_nonzero(np.abs(sample-rho[j]) >= abs(rho[j]-1))) / (len(sample)+1))
        result["terms"][label(group)] = term
    return result


def bh(terms):
    items = sorted((row["p"], name) for name, row in terms.items() if row["p"] is not None)
    previous = 1.
    for index in range(len(items)-1, -1, -1):
        p, name = items[index]
        previous = min(previous, p*len(items)/(index+1))
        terms[name]["q"] = previous


def panel(games, groups, cfg):
    results = {}
    for lineup in LINEUPS:
        results[lineup] = {subset: fit(contrasts(games, lineup, subset), groups, cfg,
                                     intervals=subset in ("all", "shortlist"))
                           for subset in ("all", "shortlist", "quiet", "contact", *SEATS)}
        bh(results[lineup]["all"]["terms"])
    return results


def nominate(results, cfg):
    return {lineup: {name: 1 if row["rho"] > 1 else -1 for name, row in panel["all"]["terms"].items()
                     if row["weight"] is not None and row.get("q", 1.) <= cfg["alpha"] and
                     abs(row["rho"]-1) >= cfg["delta"]} for lineup, panel in results.items()}


def confirm(nominations, results, confirmation_groups):
    single = {label(group) for group in confirmation_groups if len(group)==1}
    confirmed = {lineup: {} for lineup in nominations}
    for lineup, entries in nominations.items():
        for name, direction in entries.items():
            row = results[lineup]["all"]["terms"].get(name, {})
            interval = row.get("interval")
            if name in single and interval and all((limit-1)*direction > 0 for limit in interval):
                confirmed[lineup][name] = interval
    return confirmed

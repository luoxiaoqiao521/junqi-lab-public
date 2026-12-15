"""Whole-game bootstrap on the native BD1 cells, including empty games."""
from collections import defaultdict
import numpy as np

from calibration import calibrated, mixture
from development import batches
from evaluate_bd2 import ENGINE_FIRST, ENGINE_N, paired_probabilities, shrink
from fit import selected
from intake import MODES, require
from statistics_bd1 import DRAWS, PHASES, SEED

TASKS = {"attack": [0], "piece": [1, 3], "hq": [4, 6], "bomb": [13], "overall": [16],
         "attack_bomb": [10], "attack_flag": [11], "piece_flag": [14], "high_hq": [15]}
ADJ = ["neither", "left", "right", "both"]


def clear(ci):
    return ci is not None and (ci[1] < .01 or ci[0] > .01)


def controls():
    require(clear([0., .0099]) and clear([.0101, .08]) and not clear([.01, .03])
            and not clear([.002, .01]) and not clear(None), "pilot boundary")
    x = np.zeros((3, 15))
    x[:, 0] = [4., 3., 0.]
    x[:, 1] = [8., 12., 0.]
    x[0, 12:14] = [-.5, .25]
    scores = interval(x)
    require(scores["valid"] == 1 and scores["ece"] == .1875 and scores["loss_ci"] == [4., 4.],
            "empty bootstrap draw")
    require(interval(np.zeros_like(x))["ece_ci"] is None, "empty group")
    rows = np.zeros((4, 38))
    rows[[1, 3], -12] = 1
    rows[[2, 3], -2] = 1
    require(np.array_equal(adjacency(rows), np.arange(4)), "HQ distances")
    cells = np.zeros((6, 18, 15))
    cells[[3, 5], 16, 0] = 2
    cells[[3, 5], 16, 1] = -np.log([.4, .5])
    cells[5, 14, 0] = 1
    require(transfer_count(np.array([[.4, .5]]), cells) == 2, "known endpoint")
    rows = np.array([[2, 0, 1, 1], [0, 0, 3, 2], [0, 0, 2, 2]])
    binary = all_bombs(rows, np.array([[0., 0., .2], [0., 0., .3], [0., 0., .5]]), 3)
    require(binary[0] == 3 and np.isclose(binary[1], -np.log(.14)) and
            np.isclose(abs(binary[5:]).sum()/3, 1.1/3), "all-bin bomb scoring")


def transfer_count(rows, cells):
    # Native scoring includes revealed enemy flags. The feature matrix contains
    # only hidden pieces. Each omitted certain call has probability one in both arms.
    total = int(cells[5, 16, 0])
    require(0 <= total-len(rows) <= cells[5, 14, 0] and total == cells[3, 16, 0],
            "transfer coverage")
    require(np.all(np.abs(-np.log(rows).sum(axis=0)-cells[[3, 5], 16, 1]) <= 1e-6*total),
            "transfer loss")
    return total


def fit_alpha(native, models, temperatures, maps, start):
    games = range(ENGINE_FIRST, ENGINE_FIRST+ENGINE_N)
    pairs, n = [], 0
    for batch, ps in batches(native, models, temperatures, games, start, engine=True):
        pred = calibrated(batch, ps, maps)
        rows = np.vstack(paired_probabilities(batch, pred))
        cells = batch.score(pred).sum(axis=0)
        n += transfer_count(rows, cells)
        pairs.append(rows)
    require(len(pairs) == ENGINE_N, "practice games")
    observations = np.vstack(pairs)
    return dict(first=ENGINE_FIRST, games=ENGINE_N, certain=n-len(observations), **shrink(observations, n))


def adjacency(rows):
    # Last two 11-column feature blocks end in distances to source and target.
    left = (rows[:, -13:-11] == 1).any(axis=1)
    right = (rows[:, -2:] == 1).any(axis=1)
    return left.astype(int) + 2*right


def flags(rows, probabilities, target):
    result = np.zeros((len(PHASES), len(ADJ), 3))
    if len(rows):
        require(rows.shape[1] == 38, "HQ feature schema")
        use = selected(rows, 2)
        r = rows[use]
        phase = np.searchsorted([30, 80], r[:, 1])
        np.add.at(result, (phase, adjacency(r)), np.column_stack(
            [np.ones(len(r)), np.zeros(len(r)), (probabilities[use, 1]-r[:, 0])**2]))
    require(np.allclose(result.sum(axis=1)[:, [0, 2]], target[:, [0, 2]], atol=1e-6),
            "HQ diagnostic denominator")
    return result


def all_bombs(rows, pred, n):
    # Known enemy flags omitted from the feature table have P(bomb)=0, y=0.
    cell = np.zeros(15)
    cell[0] = n
    if len(rows):
        use = selected(rows, 1)
        p, y = pred[use, 2], (rows[use, 0] == 2).astype(float)
        require(len(p) <= n and ((p >= 0) & (p <= 1)).all(), "bomb denominator")
        cell[1:5] = -np.log(np.where(y, p, 1-p)).sum(), ((p-y)**2).sum(), p.sum(), y.sum()
        np.add.at(cell[5:], np.minimum(9, (10*p).astype(int)), p-y)
    require(np.isfinite(cell).all(), "bomb support")
    return cell


def game_stats(batch, ps, maps, alpha, check=None):
    calibrated_ps = calibrated(batch, ps, maps)
    predictions = dict(B=mixture(batch, ps, 1.), bd2=ps, calibrated=calibrated_ps,
                       L=mixture(batch, calibrated_ps, alpha))
    if check is not None:
        check(batch, predictions["L"])
    cells = {}
    for name, pred in predictions.items():
        scored = batch.score(pred)
        src = scored[:, 3 if name == "B" else 5]
        by_task = {key: src[:, indices].sum(axis=1) for key, indices in TASKS.items()}
        diag = flags(batch.rows[2], pred[2], by_task["hq"])
        for key, rows in by_task.items():
            cells[f"{name}/{key}"] = rows.sum(axis=0)
        cells[f"{name}/all_bombs"] = all_bombs(batch.rows[1], pred[1], cells[f"{name}/piece"][0])
        for i, phase in enumerate(PHASES):
            cells[f"{name}/hq/{phase}"] = by_task["hq"][i]
            for j, adj in enumerate(ADJ):
                cells[f"{name}/hq/{phase}/{adj}"] = diag[i, j]
        for j, adj in enumerate(ADJ):
            cells[f"{name}/hq/total/{adj}"] = diag[:, j].sum(axis=0)
    return cells


def interval(samples):
    n = samples[:, 0]
    valid = n[1:] > 0
    result = dict(n=float(n[0]), valid=int(valid.sum()))
    names = {"brier": samples[:, 2]}
    if samples.shape[1] == 15:
        names.update(loss=samples[:, 1], confidence=samples[:, 3], frequency=samples[:, 4],
                     ece=np.abs(samples[:, 5:]).sum(axis=1))
    for key, values in names.items():
        result[key] = float(values[0]/n[0]) if n[0] else None
        ratios = values[1:][valid]/n[1:][valid]
        result[key+"_ci"] = np.quantile(ratios, [.025, .975]).tolist() if len(ratios) else None
    return result


def bootstrap(groups, projected=None):
    rng = np.random.default_rng(SEED)
    combined, by_mode = {}, {}
    for mode in MODES:
        if mode not in groups:
            continue
        games = groups[mode]
        n = len(games)
        size = projected[mode] if projected else n
        weights = rng.multinomial(size, np.full(n, 1/n), size=DRAWS)
        weights = np.vstack([np.full(n, size/n), weights])
        by_mode[mode] = {}
        for key in games[0]:
            if projected and not key.endswith("/bomb"):
                continue
            x = np.stack([g[key] for g in games])
            sample = weights @ x
            combined[key] = combined.get(key, 0)+sample
            item = interval(sample)
            item["contributing"] = int(np.count_nonzero(x[:, 0]))
            by_mode[mode][key] = item
    return dict(pooled={k: interval(v) for k, v in combined.items()}, by_mode=by_mode)


def validation(native, models, temperatures, maps, alpha, games, start):
    results = defaultdict(list)
    for batch, ps in batches(native, models, temperatures, games, start):
        results[batch.mode].append(game_stats(batch, ps, maps, alpha))
    require(sum(map(len, results.values())) == len(games), "missing validation game")
    return results

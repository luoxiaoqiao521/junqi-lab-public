"""All resampling uses paired whole-game totals, including all four viewers."""
import csv
import numpy as np
from intake import require

ARMS = ["A", "B_human", "C_human", "B_library", "C_library"]
PHASES = ["0-30", "31-80", "81+"]
TASKS = ["collision", "rank_1", "rank_2", "rank_3", "hq_1", "hq_2", "hq_3",
         "reveal_1", "reveal_2", "reveal_3", "high_bomb", "high_flag", "high_lose",
         "high_rank_bomb", "high_rank_flag", "high_hq", "overall", "after15"]
DRAWS = 2000
SEED = 20261214


def metric(row):
    n = row[0]
    if not n:
        return dict(n=0, loss=None, brier=None, ece=None)
    return dict(n=int(n), loss=row[1]/n, brier=row[2]/n, confidence=row[3]/n,
                frequency=row[4]/n, ece=np.abs(row[5:]).sum()/n)


def cells(arms):
    result = {}
    for arm, block in zip(ARMS, arms, strict=True):
        scores = {name: metric(row) for name, row in zip(TASKS, block, strict=True)}
        for name, first in [("rank", 1), ("hq", 4), ("reveal", 7)]:
            scores[name] = metric(block[first]+block[first+2])
        result[arm] = scores
    return result


def tables(groups):
    result = {}
    for mode, data in groups.items():
        phases = data.sum(axis=0)
        result[mode] = {key: cells(row) for key, row in zip(PHASES, phases, strict=True)}
        result[mode]["all"] = cells(phases.sum(axis=0))
    return result


def export(path, summary):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        fields = ["n", "loss", "brier", "ece", "confidence", "frequency"]
        writer.writerow(["mode", "phase", "arm", "task", *fields])
        for mode, phases in summary["tables"].items():
            for phase, arms in phases.items():
                for arm, metrics in arms.items():
                    for task, row in metrics.items():
                        writer.writerow([mode, phase, arm, task, *(row.get(key) for key in fields)])


def compact(data):
    total = data.sum(axis=1)
    same = total[:, :, [0, 4, 6, 16, 17], 0]
    require((same == same[:, :1]).all(), "unpaired metrics")
    contact = total[:, :, 0]
    flags = total[:, :, 4]+total[:, :, 6]
    require((total[:, :, 16, 0] == contact[:, :, 0]*2+flags[:, :, 0]).all(), "pooled denominator")
    return np.concatenate((contact[:, :, :2], contact[:, :, 5:], flags[:, :, [0, 2]],
                           total[:, :, 16, :2], total[:, :, 17, :2]), axis=2)


def estimates(rows, arm):
    a, b, c = rows[:, 0], rows[:, arm-1], rows[:, arm]
    require((c[:, [0, 12, 14, 16]] > 0).all(), "empty threshold")
    return dict(collision_ece=np.abs(c[:, 2:12]).sum(axis=1)/c[:, 0],
                overall_gain=1-c[:, 15]/a[:, 15], hq_brier=c[:, 13]/c[:, 12],
                behaviour_gain=1-c[:, 17]/b[:, 17], collision_gain=1-c[:, 1]/a[:, 1])


def cluster(groups, projected=None):
    rng = np.random.default_rng(SEED)
    samples = np.zeros((DRAWS+1, 5, 18))
    for mode, data in groups.items():
        units = compact(data)
        size = len(units)
        n = projected[mode] if projected else size
        center = units.sum(axis=0) * (n/size)
        samples[0] += center
        # Project each mode's empirical deviations at its own target sample size.
        for lo in range(0, DRAWS, 100):
            counts = rng.multinomial(size, np.full(size, 1/size), size=100)
            draws = (counts @ units.reshape(size, -1)).reshape(100, 5, 18)
            samples[lo+1:lo+101] += center + (draws-units.sum(axis=0))*np.sqrt(n/size)
    result = {}
    for source, arm in [("human", 2), ("library", 4)]:
        rows = estimates(samples, arm)
        result[source] = {key: dict(value=float(a[0]), ci95=np.quantile(a[1:], [.025, .975]).tolist())
                          for key, a in rows.items()}
    return result


def clear(interval):
    lo, hi = interval
    return lo > 0 or hi < 0 or (lo >= -.075 and hi <= .075)


def decisions(estimates_by_prior):
    results = {}
    for source, rows in estimates_by_prior.items():
        thresholds = dict(collision_ece=rows["collision_ece"]["value"] < .04,
                          overall_gain=rows["overall_gain"]["value"] >= .15,
                          hq_brier=rows["hq_brier"]["value"] < .20)
        results[source] = dict(thresholds=thresholds, search=all(thresholds.values()),
                               behaviour=rows["behaviour_gain"]["value"] >= .03)
    return results


def controls():
    require(clear([.001, .2]) and clear([-.075, .075]) and not clear([0, .09]), "interval boundaries")
    values = np.zeros((3, 5, 18))
    values[:, :, [0, 1, 12, 13, 14, 15, 16, 17]] = [100, 50, 10, 3, 210, 100, 40, 25]
    values[:, 2, [2, 3, 15, 17]] = [4, -2, 80, 24]
    check = estimates(values, 2)
    require(np.allclose([v[0] for v in check.values()], [.06, .20, .30, .04, 0]), "metric formula")
    require(metric(np.zeros(15))["loss"] is None, "unobserved cell")

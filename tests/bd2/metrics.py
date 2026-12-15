"""Paired game bootstrap in BD1 units, stratified by mode."""
import numpy as np
from intake import require
import statistics_bd1 as bd1

HIGH = {"high_bomb": 10, "high_flag": 11, "high_rank_bomb": 13, "high_rank_flag": 14, "high_hq": 15}
LIMITS = dict(collision_ece=.04, gain_A=.15, gain_B=.03, hq_brier=.20, **{k: .01 for k in HIGH})


def tables(groups):
    output = {}
    for mode, games in groups.items():
        phases = games.sum(axis=0)
        output[mode] = {}
        for name, block in zip([*bd1.PHASES, "all"], [*phases, phases.sum(axis=0)], strict=True):
            baseline = bd1.cells(block[:5])
            learned = {key: bd1.metric(cell) for key, cell in zip(bd1.TASKS, block[5], strict=True)}
            for key, index in (("rank", 1), ("hq", 4), ("reveal", 7)):
                learned[key] = bd1.metric(block[5, index]+block[5, index+2])
            output[mode][name] = dict(**baseline, learned=learned)
    return output


def units(data):
    compact = bd1.compact(data)
    learned = data[:, :, 5].sum(axis=1)
    extra = [learned[:, j, :][:, [0, *range(5, 15)]] for j in HIGH.values()]
    return np.column_stack([compact[:, [0, 3, 5], 15], compact[:, 5, 12:14],
                            compact[:, 5, 0], compact[:, 5, 2:12], *extra])


def decide(name, values):
    good = values[np.isfinite(values)]
    t = LIMITS[name]
    if not len(good) or not np.isfinite(values[0]):
        return dict(value=None, ci95=None, valid=0, threshold=t, go=False)
    valid = np.isfinite(values[1:])
    interval = np.quantile(values[1:][valid], [.025, .975]).tolist() if valid.any() else None
    go = values[0] >= t if name.startswith("gain_") else values[0] < t
    return dict(value=float(values[0]), ci95=interval, valid=int(valid.sum()), threshold=t, go=bool(go))


def cluster(groups, sizes=None):
    rng = np.random.default_rng(bd1.SEED)
    samples = np.zeros((bd1.DRAWS+1, 16+11*len(HIGH)))
    for mode, data in groups.items():
        x = units(data)
        size = len(x)
        ratio = sizes[mode]/size if sizes else 1.
        total = x.sum(axis=0)
        samples[0] += total*ratio
        for i in range(0, bd1.DRAWS, 100):
            weights = rng.multinomial(size, np.full(size, 1/size), size=100)
            samples[i+1:i+101] += total*ratio+(weights@x-total)*np.sqrt(ratio)
    with np.errstate(invalid="ignore", divide="ignore"):
        values = dict(gain_A=1-samples[:, 2]/samples[:, 0], gain_B=1-samples[:, 2]/samples[:, 1],
                      hq_brier=samples[:, 4]/samples[:, 3])
        for i, key in enumerate(["collision_ece", *HIGH]):
            pos = 5+i*11
            n = samples[:, pos]
            values[key] = np.where(n > 0, np.abs(samples[:, pos+1:pos+11]).sum(axis=1)/n, np.nan)
    return {name: decide(name, value) for name, value in values.items()}


def clear(ci):
    if ci is None:
        return False
    lo, hi = ci
    return hi < .15 or lo > .15 or (lo >= .15-.075 and hi <= .15+.075)


def summarize(groups):
    intervals = cluster(groups)
    strata = {}
    for mode, data in groups.items():
        strata[mode] = {name: cluster({mode: data[:, i:i+1]}) for i, name in enumerate(bd1.PHASES)}
        strata[mode]["all"] = cluster({mode: data})
    return dict(counts={key: len(g) for key, g in groups.items()}, intervals=intervals,
                by_mode_phase=strata, tables=tables(groups), go=all(item["go"] for item in intervals.values()))


def controls():
    bd1.controls()
    require(clear([.10, .20]) and clear([-.10, .149]) and not clear([0., .16]), "pilot rule")
    require(decide("gain_B", np.array([.03]*3))["go"], "gain inclusive")
    require(not decide("collision_ece", np.array([.04]*3))["go"], "ECE strict")
    require(not decide("high_flag", np.array([np.nan]*3))["go"], "empty group")
    x = np.zeros((2, 3, 6, 18, 15))
    x[:, 0, :, 0, [0]] = 10
    x[:, 0, :, 4, 0] = 5
    x[:, 0, :, 4, 2] = 1.25
    x[:, 0, :, 16, 0] = 25
    x[:, 0, :, 16, 1] = [100, 85, 90, 80, 90, 72]
    x[:, 0, 5, 0, 5:7] = [.3, -.2]
    x[:, 0, 5, 10, [0, 13]] = [10, -.05]
    stats = cluster({"dark": x})
    require(np.allclose([stats[k]["value"] for k in ("gain_A", "gain_B", "hq_brier", "collision_ece",
                                                       "high_bomb")], [.28, .10, .25, .05, .005]), "bootstrap")

"""Freeze package fingerprints and score the controller-authorized panels once."""
from collections import defaultdict
import json
from time import perf_counter

from development import BD2, OUT, batches, frozen, setup
from diagnostics import bootstrap, game_stats
from evaluate_bd2 import ENGINE_FIRST, ENGINE_N
from fit import load
from intake import behaviour, digest, layout_library, require
from native_check import build, fixtures, package_hashes, parity


def read(name):
    return json.loads((OUT / (name+".json")).read_bytes())


def load_package(result):
    freeze, maps = read("freeze"), read("maps")
    require(all(freeze["gates"].values()) and freeze["bd2"] == result["bd2"], "freeze provenance")
    require(freeze["weights"] == digest(OUT / "weights.h") and freeze["maps"] == digest(OUT / "maps.json")
            and maps["alpha"] == freeze["transfer_fit"]["alpha"], "weights or alpha changed")
    require(freeze["library_prior"] == digest(BD2 / "library.json"), "B prior drift")
    result.update(packages=package_hashes(freeze["library_prior"], freeze["weights"]),
                  weights=freeze["weights"], library_prior=freeze["library_prior"],
                  transfer_fit=freeze["transfer_fit"], freeze=digest(OUT / "freeze.json"))
    return {tuple(row[:3]): row[3] for row in maps["maps"]}, maps["alpha"]


def prepare(result, test):
    native = build()
    if test:
        native, models, temperatures, games, hashes = setup(test=True, native=native)
    else:
        meta = frozen()
        hashes = native.fingerprints()
        require(all(hashes[k] == v for k, v in meta["hashes"].items() if k != "bd2.dll"), "profiles")
        layout_library(native)
        native.setup([json.loads((BD2 / "library.json").read_bytes())]*10, behaviour()[1])
        models, temperatures = load("full", meta["fit"]), meta["calibration"]["temperatures"]
        games = range(ENGINE_FIRST, ENGINE_FIRST+ENGINE_N)
    result["hashes"] = hashes
    return native, models, temperatures, games


def summarize(groups):
    report = bootstrap(groups)
    for cells in [report["pooled"], *report["by_mode"].values()]:
        high = cells["L/bomb"]
        # Coverage only, by controller ruling. A degenerate interval is not evidence.
        cells["L/bomb"] = dict(n=high["n"], contributing=high.get("contributing",
            sum(item["L/bomb"]["contributing"] for item in report["by_mode"].values())), ece=None, ece_ci=None)
    return report


def evaluate(result, start, native, models, temperatures, maps, alpha, games):
    engine = result["stage"] == "transfer"
    errors, groups = [], defaultdict(list)
    def compare(batch, ps):
        errors.append(parity(batch, ps))
    t = perf_counter()
    for batch, ps in batches(native, models, temperatures, games, start, engine):
        groups[batch.mode].append(game_stats(batch, ps, maps, alpha, compare))
    result.update(score_seconds=perf_counter()-t, counts={m: len(g) for m, g in groups.items()},
                  inference_error=max(errors), metrics=summarize(groups))
    pooled = result["metrics"]["pooled"]
    result["gates"]["replay_parity"] = max(errors) <= 1e-6
    result["gates"]["coverage"] = result["counts"] == ({"dark": ENGINE_N} if engine else
                                                       result["panel"]["folds"]["test"])
    for key in ("L/overall", "L/piece", "L/all_bombs", "L/hq"):
        result["gates"][key] = all(pooled[key][m] is not None for m in ("ece_ci", "loss_ci", "brier_ci"))
    if engine:
        result["gates"]["fit_parity"] = abs(pooled["L/overall"]["loss"]-result["transfer_fit"]["minimum"]) < 1e-6
    else:
        ci = pooled["calibrated/bomb"]["ece_ci"]
        result["gates"]["measured"] = ci is not None
        result["target"] = "not_met" if ci and ci[0] > .01 else "met" if ci and ci[1] < .01 else "uncertain"


def same_freeze(result, other):
    return all(other[k] == result[k] for k in ("packages", "freeze", "source", "bd2", "proof", "weights"))


def run(result, start):
    stage = result["stage"]
    test = stage == "full"
    maps, alpha = load_package(result)
    if stage in ("full", "transfer"):
        require(not (OUT / (stage+".opened")).exists(), "already scored")
    if test:
        engine = read("transfer")
        require(same_freeze(result, engine) and all(engine["gates"].values()), "transfer validation")
    native, models, temperatures, games = prepare(result, test)
    result["fixtures"] = fixtures(native, models, temperatures, maps, alpha)
    result["gates"]["isolation_determinism_parity"] = True
    if stage == "verify":
        for label in ("transfer", "full"):
            saved = read(label)
            require(same_freeze(result, saved) and (OUT / (label+".opened")).read_text() ==
                    digest(OUT / "freeze.json"), "seal or implementation changed")
            result["gates"][label] = all(saved["gates"].values())
            result[label] = digest(OUT / (label+".json"))
        result["target"] = read("full")["target"]
    elif stage in ("full", "transfer"):
        with (OUT / (stage+".opened")).open("x") as marker:
            marker.write(result["freeze"])
        result["bd2_test_uses"] = 2 if test else 1
        evaluate(result, start, native, models, temperatures, maps, alpha, games)

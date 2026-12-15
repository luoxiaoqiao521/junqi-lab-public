"""Run via tools/cpu_lock.py. Do not emit records, labels, paths or identifiers."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
import traceback

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / "build/venv-train/Scripts/python.exe"
if not sys.flags.isolated or Path(sys.executable) != PYTHON:
    raise SystemExit(subprocess.call([str(PYTHON), "-I", "-B", *sys.argv]))
os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="6")
sys.path[:0] = [str(ROOT / name) for name in ("tests/bd3", "tests/bd2", "tests/bd1", "tests/rv2", "tools")]

from c3_human_layout_prior import peak_memory, save
from development import BD2, OUT, counts, frozen, halves, setup
import calibration
import diagnostics
import evaluation
from intake import MODES, digest, require
from statistics_bd1 import DRAWS, SEED
from export_trees import export


def controls():
    graph = [{0, 2}, {1}, {0, 2}, {3}]
    require(halves(graph, [*MODES, *MODES[::-1]]) == [[0, 2], [1, 3]], "group split")
    calibration.controls()
    diagnostics.controls()


def implementation():
    sources = [*sorted(p for p in (ROOT / "tests/bd3").iterdir() if p.suffix in (".py", ".cpp", ".h")),
               Path(__file__)]
    return sha256(b"".join(p.read_bytes().replace(b"\r\n", b"\n") for p in sources)).hexdigest()


def read(stage):
    return json.loads((OUT / (stage+".json")).read_bytes())


def pilot(result, native, models, temperatures, sample, start):
    pre = read("preflight")
    require(all(pre["gates"].values()) and not pre["pool_modes"] and
            all(result[key] == pre[key] for key in ("panel", "bd2", "proof")), "preflight")
    require(not (OUT / "pilot.json").exists(), "pilot already scored")
    fit, validation = sample
    maps, result["selection"] = calibration.fit_maps(native, models, temperatures, fit, start)
    result["fit_seconds"] = perf_counter()-start-result["setup_seconds"]
    print("Development mappings fitted", len(maps), flush=True)
    t = perf_counter()
    result["transfer_fit"] = shrink = diagnostics.fit_alpha(native, models, temperatures, maps, start)
    result["transfer_seconds"] = perf_counter()-t
    result["gates"]["transfer"] = shrink["games"] == 300 and 0 <= shrink["alpha"] <= 1
    print("Transfer games", shrink["games"], flush=True)
    save(OUT, "pilot-fit.json", dict(maps=[[*k, v] for k, v in sorted(maps.items())], alpha=shrink["alpha"],
                                    source=result["source"], bd2=result["bd2"]))
    result["fit_sha256"] = digest(OUT / "pilot-fit.json")
    t = perf_counter()
    groups = diagnostics.validation(native, models, temperatures, maps, shrink["alpha"], validation, start)
    result["validation"] = stats = diagnostics.bootstrap(groups)
    result["projected"] = forecast = diagnostics.bootstrap(groups, result["panel"]["folds"]["test"])
    result["validation_seconds"] = perf_counter()-t
    result["gates"]["counts"] = all(
        len(groups[m]) == pre["development"]["validation"][m]["games"] and
        stats["by_mode"][m]["bd2/bomb"]["n"] == pre["development"]["validation"][m]["events"]
        for m in MODES)
    result["gates"]["clear"] = diagnostics.clear(forecast["pooled"]["L/bomb"]["ece_ci"])


def check_pilot(result):
    saved = read("pilot")
    fit = read("pilot-fit")
    require(saved["source"] == fit["source"] and
            digest(OUT / "pilot.json") == "752e239c0667e666bca3f01bd7fea35cd42c4a2e99ccdf8ebd669dc3b67c3fcf",
            "pilot changed since ruling")
    require(saved["bd2"] == result["bd2"] == fit["bd2"] and
            saved["fit_sha256"] == digest(OUT / "pilot-fit.json"), "fit drift")
    require(fit["alpha"] == saved["transfer_fit"]["alpha"], "alpha drift")
    ci = saved["projected"]["pooled"]["L/bomb"]["ece_ci"]
    require(diagnostics.clear(ci) == saved["gates"]["clear"], "pilot decision")
    # Controller ruling after the pilot. The raw "clear" bit on the mixture
    # is degenerate: all nonempty bootstrap draws repeat the same game.
    support = {m: saved["validation"]["by_mode"][m]["L/bomb"]["contributing"] for m in MODES}
    require(support == {"dark": 1, "double_open": 0}, "pilot coverage")
    forecast = saved["projected"]["pooled"]["calibrated/bomb"]["ece_ci"]
    require(diagnostics.clear(forecast) and all(saved["gates"].values()), "unclear pilot")
    result.update(projected_ci=forecast, pilot_games=support, pilot_sha256=digest(OUT / "pilot.json"))
    result["gates"]["pilot"] = True


def freeze(result, native, models, temperatures, sample, start):
    check_pilot(result)
    require(not (OUT / "full.opened").exists() and not (OUT / "freeze.json").exists(), "already frozen")
    games = sample[0]+sample[1]
    maps, result["selection"] = calibration.fit_maps(native, models, temperatures, games, start)
    print("Full development games", len(games), flush=True)
    result["transfer_fit"] = shrink = diagnostics.fit_alpha(native, models, temperatures, maps, start)
    result["gates"]["transfer"] = shrink["games"] == 300 and 0 <= shrink["alpha"] <= 1
    save(OUT, "maps.json", dict(maps=[[*k, v] for k, v in sorted(maps.items())], alpha=shrink["alpha"]))
    export(OUT / "weights.h", models, temperatures, maps, shrink["alpha"])
    result.update(maps=digest(OUT / "maps.json"), weights=digest(OUT / "weights.h"),
                  library_prior=frozen()["library_prior"], temperatures=temperatures)


def run(stage):
    start = perf_counter()
    controls()
    meta = frozen()
    result = dict(schema=1, stage=stage, gates=dict(config=True), bd2=digest(BD2 / "full-frozen.json"),
                  program=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                  panel=meta["panel"], proof=meta["proof_sha256"])
    result.update(source=implementation(), bootstrap_seed=SEED, draws=DRAWS)
    if stage in ("native", "transfer", "full", "verify"):
        check_pilot(result)
        evaluation.run(result, start)
    else:
        native, models, temperatures, sample, hashes = setup()
        result.update(hashes=hashes, setup_seconds=perf_counter()-start)
        result["gates"]["folds"] = True
        if stage == "preflight":
            result["development"] = counts(native, models, temperatures, sample, start)
            result["pool_modes"] = sum(x["double_open"]["events"] for x in result["development"].values()) < 50
        elif stage == "pilot":
            pilot(result, native, models, temperatures, sample, start)
        else:
            freeze(result, native, models, temperatures, sample, start)
    result.update(seconds=perf_counter()-start, peak_bytes=peak_memory())
    save(OUT, stage+".json", result)
    if "metrics" in result:
        pooled = result.pop("metrics")["pooled"]
        result["summary"] = {k: pooled[k] for k in ("calibrated/bomb", "L/bomb", "L/all_bombs", "L/overall")}
    if stage == "pilot":
        result["forecast"] = result.pop("projected")["pooled"]
        result.pop("validation")
        result.pop("selection")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["preflight", "pilot", "freeze", "native", "transfer", "full", "verify"],
                        default="verify")
    args = parser.parse_args()
    try:
        result = run(args.stage)
    except Exception as error:
        result = dict(gates={"execution": False}, error=type(error).__name__,
                      stack=[(t.name, t.lineno) for t in traceback.extract_tb(error.__traceback__)])
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return int(not all(result["gates"].values()))


if __name__ == "__main__":
    raise SystemExit(main())

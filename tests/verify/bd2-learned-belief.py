"""Run stages under tools/cpu_lock.py. Default verification never reopens the test fold."""
from pathlib import Path
import argparse
from hashlib import sha256
import json
import os
import subprocess
import sys
from time import perf_counter
import traceback

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / "build/venv-train/Scripts/python.exe"
if not sys.flags.isolated or Path(sys.executable) != PYTHON:
    raise SystemExit(subprocess.call([str(PYTHON), "-I", "-B", *sys.argv]))
os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="6")
sys.path[:0] = [str(ROOT / name) for name in ("tests/bd2", "tests/bd1", "tests/rv2", "tools")]
import lightgbm
import numpy as np
import scipy
from bridge import OUT, PROOF, Bridge, build, CLASSES, FIELDS
from c3_human_layout_prior import save, peak_memory
from evaluate_bd2 import evaluate, ENGINE_FIRST, ENGINE_N
from fit import train, calibrate, isolation, load, normalize, margins
from intake import census, digest, require, behaviour, layout_library
from metrics import controls, cluster, clear, LIMITS
from panel import split
from statistics_bd1 import export, SEED, DRAWS


def read(name):
    return json.loads((OUT / (name+".json")).read_bytes())


def implementation():
    paths = sorted(p for p in (ROOT / "tests/bd2").iterdir() if p.suffix in (".cpp", ".h", ".py"))
    return sha256("".join(digest(path) for path in paths).encode()).hexdigest()


def config(native, stage):
    return dict(stage=stage, schema=1, bootstrap_seed=SEED, draws=DRAWS, hashes=native.fingerprints(),
                source=implementation(), program=subprocess.check_output(["git", "rev-parse", "HEAD"],
                                                                         cwd=ROOT, text=True).strip(),
                dependencies=dict(lightgbm=lightgbm.__version__, numpy=np.__version__, scipy=scipy.__version__),
                proof_sha256=digest(PROOF), gates={"config": True})


def parity(native, game):
    batch = native.extract(game)
    p = [normalize(margins(r[:, FIELDS:], k), 1.) for r, k in zip(batch.rows, CLASSES, strict=True)]
    cells = batch.score(p)
    batch.close()
    require(np.array_equal(cells[:, :5], native.score(game)), "BD1 baseline parity")
    require(np.allclose(cells[:, 5, :10, :3], cells[:, 3, :10, :3], rtol=1e-5, atol=1e-6),
            "B margin alignment")


def human(native, stage, start, result):
    if stage == "full":
        require(read("pilot")["gates"]["clear"] and read("pilot")["source"] == implementation(), "pilot gate")
        require(not (OUT / "test.opened").exists(), "test consumed")
    games, priors, weights, census_info = census(native)
    panel, counts = split(native, games)
    native.setup(priors, weights)
    require(all(g.fold >= 0 for g in games), "C3 coverage")
    result.update(panel=counts, census=census_info)
    result["gates"]["split"] = True
    if stage == "pilot":
        save(OUT, "library.json", priors[-1])
        for mode in counts["folds"]["train"]:
            parity(native, next(g for g in panel["train"] if g.mode == mode))
    else:
        require(counts == read("pilot")["panel"] and census_info["library_sha256"] ==
                read("pilot")["census"]["library_sha256"], "split or library drift")
    result.update(library_prior=digest(OUT / "library.json"), setup_seconds=perf_counter()-start)
    training = panel["train"]
    if stage == "pilot":
        training = training[:round(.30*len(training))]
    models, result["fit"] = train(native, training, stage, start)
    print(json.dumps(result["fit"]), flush=True)
    then = perf_counter()
    result["calibration"] = cal = calibrate(native, panel["calibration"], models, start)
    result["calibration_seconds"] = perf_counter()-then
    result["pairs"] = isolation(native, models, cal["temperatures"])
    result["gates"]["isolation"] = True
    save(OUT, stage+"-frozen.json", result)
    if stage == "full":
        with (OUT / "test.opened").open("x") as seal:
            seal.write(digest(OUT / "full-frozen.json"))
    sample = panel["pilot" if stage == "pilot" else "test"]
    groups, result["statistics"] = evaluate(native, sample, models, cal["temperatures"], start)
    result["gates"]["coverage"] = sum(map(len, groups.values())) == len(sample)
    if stage == "pilot":
        result["projected"] = estimates = cluster(groups, counts["folds"]["test"])
        result["gates"]["clear"] = clear(estimates["gain_A"]["ci95"])
    else:
        result["gates"]["measured"] = all(v["ci95"] is not None for v in result["statistics"]["intervals"].values())


def setup_saved(native):
    full = read("full")
    frozen = read("full-frozen")
    require(all(full[k] == frozen[k] for k in ("fit", "calibration", "panel", "source", "library_prior")),
            "changed after model freeze")
    require(full["source"] == implementation() and all(full["gates"].values()), "full provenance")
    require(digest(OUT / "library.json") == full["library_prior"], "library margin pin")
    layout_library(native)
    native.setup([read("library")]*10, behaviour()[1])
    return full, load("full", full["fit"]), full["calibration"]["temperatures"]


def transfer(native, start, result):
    full, models, temperatures = setup_saved(native)
    result.update(seed=ENGINE_FIRST, games=ENGINE_N, policy="v3-native-proof", model=full["fit"]["heads"])
    seeds = list(range(ENGINE_FIRST, ENGINE_FIRST+ENGINE_N))
    _, report = evaluate(native, seeds, models, temperatures, start, transfer=True)
    result["statistics"] = report
    result["gates"]["engine"] = report["counts"] == {"dark": ENGINE_N}


def verify(native, result):
    full, models, temperatures = setup_saved(native)
    pilot, engine = read("pilot"), read("transfer")
    pairs = isolation(native, models, temperatures)
    intervals = full["statistics"]["intervals"]
    result.update(pairs=pairs, intervals=intervals, go=full["statistics"]["go"],
                  shrinkage=engine["statistics"]["shrinkage"], panel=full["panel"])
    result["gates"].update(
        isolation=pairs == full["pairs"] and all(v == 32 for v in pairs.values()),
        pilot=all(pilot["gates"].values()) and clear(pilot["projected"]["gain_A"]["ci95"]),
        full=set(intervals) == set(LIMITS) and all(v["ci95"] is not None for v in intervals.values()),
        once=(OUT / "test.opened").read_text() == digest(OUT / "full-frozen.json"),
        transfer=engine["statistics"]["counts"] == {"dark": ENGINE_N} and engine["model"] == full["fit"]["heads"],
        fingerprints=all(r["source"] == implementation() and r["proof_sha256"] == digest(PROOF)
                         and r["csv"] == digest(OUT / (r["stage"]+".csv")) for r in (pilot, full, engine)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["pilot", "full", "transfer", "verify"], default="verify")
    stage = parser.parse_args().stage
    start = perf_counter()
    result = {"gates": {}}
    try:
        controls()
        native = Bridge(build())
        result = config(native, stage)
        if stage == "verify":
            verify(native, result)
        elif stage == "transfer":
            transfer(native, start, result)
        else:
            human(native, stage, start, result)
        if stage != "verify":
            csv = OUT / (stage+".csv")
            export(csv, result["statistics"])
            result["csv"] = digest(csv)
        result.update(seconds=perf_counter()-start, peak_bytes=peak_memory())
        save(OUT, stage+".json", result)
        if "statistics" in result:
            result["intervals"] = result["statistics"]["intervals"]
            del result["statistics"]
        result.pop("census", None)
    except Exception as error:
        result = dict(gates={"execution": False}, error=type(error).__name__,
                      stack=[(t.name, t.lineno) for t in traceback.extract_tb(error.__traceback__)])
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return int(not all(result["gates"].values()))


if __name__ == "__main__":
    raise SystemExit(main())

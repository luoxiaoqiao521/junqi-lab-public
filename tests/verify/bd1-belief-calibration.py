"""Run under tools/cpu_lock.py. No human row or source name is printable."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import os
from random import Random
import subprocess
import sys
from time import perf_counter

if not sys.flags.isolated:
    raise SystemExit(subprocess.call([sys.executable, "-I", "-B", *sys.argv]))

ROOT = Path(__file__).resolve().parents[2]
os.environ["OPENBLAS_NUM_THREADS"] = "1"
sys.path[:0] = [str(ROOT / name) for name in ("tests/bd1", "tests/rv2", "tools")]
import numpy as np
from c3_human_layout_prior import save, peak_memory
from intake import census, MODES, require
from native import Native, OUT, compile_native
from statistics_bd1 import cluster, tables, controls, decisions, clear, export, DRAWS, SEED

SAMPLE_SEED = 20261213
WORKERS = 6
PILOT = 100


def block(native, panel, start):
    results = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for mode, games in panel.items():
            rows = []
            for k in range(0, len(games), 24):
                require(perf_counter()-start < 1100, "lock block limit")
                rows.extend(pool.map(native.score, games[k:k+24]))
            results[mode] = np.stack(rows)
    return results


def summarize(groups):
    overall = cluster(groups)
    return dict(counts={m: len(x) for m, x in groups.items()}, intervals=overall, decisions=decisions(overall),
                by_mode={m: cluster({m: x}) for m, x in groups.items()}, tables=tables(groups))


def experiment(native, games, result, start):
    rng = Random(SAMPLE_SEED)
    panel = {mode: [g for g in games if g.mode == mode] for mode in MODES}
    for group in panel.values():
        rng.shuffle(group)
    probe = perf_counter()
    for mode in MODES:
        for game in panel[mode][:4]:
            native.score(game)
    result["probe_serial_seconds_per_game"] = (perf_counter()-probe)/8
    pilot_start = perf_counter()
    groups = block(native, {m: games[:PILOT] for m, games in panel.items()}, start)
    elapsed = perf_counter()-pilot_start
    seconds = elapsed/(PILOT*len(MODES))
    expected = seconds*len(games)
    fraction = min(1., 3600/expected)
    sizes = {m: max(PILOT, int(fraction*len(group))) for m, group in panel.items()}
    predicted = cluster(groups, sizes)
    definitive = all(clear(metrics["overall_gain"]["ci95"]) for metrics in predicted.values())
    result["pilot"] = dict(seconds=elapsed, seconds_per_game=seconds, full_seconds=expected, sizes=sizes,
                           projected=predicted, clear=definitive)
    pilot = summarize(groups)
    export(OUT / "pilot.csv", pilot)
    result["gates"]["pilot_clear"] = definitive
    save(OUT, "pilot.json", dict(**result, statistics=pilot))
    result["pilot"]["intervals"] = pilot["intervals"]
    print(json.dumps({"pilot": result["pilot"]}), flush=True)
    if not definitive:
        return
    remaining = {m: group[PILOT:sizes[m]] for m, group in panel.items() if sizes[m] > PILOT}
    for mode, extra in block(native, remaining, start).items():
        groups[mode] = np.concatenate([groups[mode], extra])
    full = summarize(groups)
    export(OUT / "full.csv", full)
    result["gates"]["coverage"] = full["counts"] == sizes
    result["intervals"] = full["intervals"]
    result["decisions"] = full["decisions"]
    result.update(seconds=round(perf_counter()-start, 3), peak_bytes=peak_memory())
    save(OUT, "full.json", dict(**result, statistics=full))


def main():
    start = perf_counter()
    gates = {}
    result = dict(gates=gates, schema=1, sample_seed=SAMPLE_SEED, bootstrap_seed=SEED, draws=DRAWS,
                  workers=WORKERS, program=subprocess.check_output(["git", "rev-parse", "HEAD"],
                                                                  cwd=ROOT, text=True).strip())
    try:
        controls()
        native = Native(compile_native())
        result["hashes"] = native.fingerprints()
        gates["config"] = True
        games, priors, weights, stats = census(native)
        result["census"] = stats
        gates["min_dark"] = sum(g.mode == "dark" for g in games) >= 300
        gates["pilot_coverage"] = all(sum(g.mode == m and g.fold >= 0 for g in games) >= 100 for m in MODES)
        gates["folds"] = all(g.fold >= 0 for g in games)
        save(OUT, "census.json", result)
        if all(gates.values()):
            native.setup(priors, weights)
            gates["isolation_32"] = True
            experiment(native, games, result, start)
    except Exception as error:
        gates["execution"] = False
        result["error"] = type(error).__name__
        trail = []
        frame = error.__traceback__
        while frame:
            trail.append((frame.tb_frame.f_code.co_name, frame.tb_lineno))
            frame = frame.tb_next
        result["stack"] = trail
    result.update(seconds=round(perf_counter()-start, 3), peak_bytes=peak_memory())
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return int(not all(gates.values()))


if __name__ == "__main__":
    raise SystemExit(main())

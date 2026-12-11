"""Recreate the 200 frozen NB trajectories and measure the proof on their observations."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
from time import perf_counter


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/dp"
CONFIG = ROOT / "config/dp-dark-proof.json"
PROFILES = {"dark": "ruleset-selfplay-cw.json", "reveal": "ruleset-selfplay-reveal-cw.json"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build():
    sys.path.insert(0, str(ROOT / "tests/nb"))
    import build as native
    native.WORK = WORK
    native.build("pilot", Path(__file__).with_name("pilot.cpp"))


def compare(baseline, deadline, hashes):
    profile, seed = baseline["profile"], baseline["seed"]
    known_misses = sum(bucket[4] for bucket in baseline["buckets"])
    command = [WORK / "pilot.exe", ROOT / "config" / PROFILES[profile], str(seed), CONFIG,
               "1" if known_misses else "0"]
    result = subprocess.run(command, capture_output=True, check=True, timeout=max(0, deadline - perf_counter()))
    row = json.loads(result.stdout)
    if any(row[key] != baseline[key] for key in ("seed", "opening", "trajectory", "result", "plies")):
        raise ValueError(f"NB baseline mismatch for {profile}/{seed}")
    if row["missed"] != known_misses:
        raise ValueError(f"NB missed-root count mismatch for {profile}/{seed}")
    return dict(row, profile=profile, inputs_sha256=hashes)


def timing(rows, field):
    times = sorted(value / 1e6 for row in rows for value in row[field])
    if not times:
        return None
    return dict(p50=times[math.ceil(.5 * len(times)) - 1], p99=times[math.ceil(.99 * len(times)) - 1],
                max=times[-1])


def summarize(rows):
    counts = {key: sum(row[key] for row in rows) for key in
              ("plies", "eligible", "won", "overrides", "budget", "ambiguous", "missed", "recovered")}
    return dict(counts, games=len(rows), proof_games=sum(row["won"] > 0 for row in rows),
                override_games=sum(row["overrides"] > 0 for row in rows), miss_games=sum(row["missed"] > 0 for row in rows),
                recovered_games=sum(row["recovered"] > 0 for row in rows), all_ms=timing(rows, "latency_ns"),
                attempt_ms=timing(rows, "attempt_ns"))


def panel(path, count):
    rows = sorted((json.loads(line) for line in path.read_bytes().splitlines()),
                  key=lambda row: (row["profile"], row["seed"]))
    nb = json.loads((ROOT / "config/nb-native-baseline.json").read_bytes())["diagnostic"]
    expected = [(profile, nb[f"{profile}_first_seed"] + index)
                for profile in PROFILES for index in range(nb["games_per_profile"])]
    if [(row["profile"], row["seed"]) for row in rows] != expected:
        raise ValueError("missing or different NB games")
    if count:
        # Probe both archived misses and negative controls before the full run.
        return sorted(rows, key=lambda row: -sum(bucket[4] for bucket in row["buckets"]))[:count]
    return rows


def run(args, config):
    directory = WORK / args.output
    directory.mkdir()
    manifest = directory / "inputs.json"
    files = [args.baseline, CONFIG, ROOT / "config/nb-native-baseline.json", WORK / "pilot.exe",
             ROOT / "sim/dark_proof.h", Path(__file__), Path(__file__).with_name("pilot.cpp")]
    files.extend(ROOT / "config" / name for name in PROFILES.values())
    manifest.write_text(json.dumps({path.name: digest(path) for path in files}, indent=2), encoding="utf-8")
    hashes = digest(manifest)
    start = perf_counter()
    deadline = start + config["pilot_seconds"]
    requests = panel(args.baseline, args.probe)
    rows = []
    output = directory / "runs.jsonl"
    with ThreadPoolExecutor(max_workers=config["lanes"]) as pool, output.open("x", encoding="utf-8") as stream:
        for row in pool.map(lambda base: compare(base, deadline, hashes), requests):
            rows.append(row)
            print(json.dumps(row), file=stream, flush=True)
    stats = dict(total=summarize(rows), seconds=perf_counter() - start, inputs_sha256=hashes,
                 runs_sha256=digest(output), **{profile: summarize([row for row in rows if row["profile"] == profile])
                                              for profile in PROFILES})
    stats["pilot_pass"] = not args.probe and stats["total"]["won"] > 0 and (
        stats["total"]["attempt_ms"]["p99"] <= config["p99_gate_ms"])
    (directory / "summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(json.dumps(stats))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", default="pilot")
    parser.add_argument("--probe", type=int, default=0)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    config = json.loads(CONFIG.read_bytes())
    if config["schema"] != "dp-dark-proof-v1" or (config["depth"], config["nodes"]) != (5, 25000):
        raise ValueError("unexpected DP budgets")
    if args.build:
        build()
    run(args, config)


if __name__ == "__main__":
    main()

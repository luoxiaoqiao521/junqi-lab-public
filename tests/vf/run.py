"""Run VF blocks with an external CPU lock and save append-only local evidence."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import zip_longest
import json
from math import ceil
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from statistics import stdev


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/vf"
EXE = WORK / "vf_v3_full.exe"
BUILT_ENGINE = ROOT / "build/junqi.exe"
ENGINE = WORK / "measurement/junqi.exe"
CONFIG = ROOT / "config/vf-v3-full.json"
RULES = ROOT / "config/ruleset-selfplay-cw.json"
OBS = ROOT / "config/observation-full.json"
DARK_OBS = ROOT / "config/observation.json"
SOURCE = ROOT / "tests/vf/v3_full.cpp"
LINEUPS = ("t1", "heuristic")
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/v3n")]
from fast_check import CORE, FLAGS, compiler_env
from parity import simulated_events
from probe import FROZEN, SOURCE as FROZEN_SOURCE, game
from estimate import layout_deltas


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def config():
    plan = json.loads(CONFIG.read_bytes())
    if (plan["schema_version"] != 1 or plan["smoke_games"] != 8 or plan["dark_games"] != 10
            or plan["minimum_blocks"] < 80 or plan["first_step_seconds"] != 600
            or plan["comparison_seconds"] != 1800 or plan["equivalence_pp"] != 2
            or digest(FROZEN_SOURCE) != FROZEN):
        raise ValueError("VF configuration or frozen reference conflicts with the ticket")
    return plan


def build():
    env = {key.upper(): value for key, value in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    private = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    subprocess.run([driver, *FLAGS, "/O2", "/MT", SOURCE, *CORE, *private, f"/Fe:{EXE}"],
                   cwd=WORK, env=env, check=True, timeout=180)


def fingerprints():
    paths = (EXE, ENGINE, CONFIG, RULES, OBS, SOURCE, DARK_OBS)
    return {path.name: digest(path) for path in paths} | {"frozen_v3": FROZEN}


def harness_fingerprints(hashes):
    # The native paired harness does not invoke the production CLI.
    return {name: value for name, value in hashes.items() if name != ENGINE.name}


def run_native(seed, mode, deadline, *args):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("VF hold budget exhausted")
    start = monotonic()
    result = subprocess.run([EXE, RULES, str(seed), mode, *args], capture_output=True, timeout=remaining)
    if result.returncode:
        raise ValueError(f"VF {mode} seed {seed}: {result.stderr.decode('utf8', 'replace').strip()}")
    return dict(json.loads(result.stdout), seconds=monotonic() - start, mode=mode)


def smoke(seed, deadline):
    with TemporaryDirectory(prefix="smoke-", dir=WORK) as folder:
        replay = Path(folder) / "smoke.jsonl"
        result = subprocess.run([ENGINE, "simulate-full", str(seed), replay, RULES, DARK_OBS, "v3-native"],
                                capture_output=True, timeout=max(1, deadline - monotonic()))
        if result.returncode:
            raise ValueError(f"simulate-full seed {seed}: {result.stderr.decode('utf8', 'replace').strip()}")
        row = run_native(seed, "smoke", deadline, replay)
        if row["smoke"]["result"] not in (1, 2, 3):
            raise ValueError(f"full visibility smoke ended abnormally for seed {seed}")
        return dict(row, production_log_sha256=digest(replay), sync_fallbacks=0)


def dark(seed, index):
    with TemporaryDirectory(prefix="dark-", dir=WORK) as folder:
        folder = Path(folder)
        row, python_events, _, _ = game(ENGINE, folder, "dark", seed, index + 1)
        native_events, seconds = simulated_events(ENGINE, "dark", seed, folder)
    first = next((i for i, (a, b) in enumerate(zip_longest(python_events, native_events)) if a != b), None)
    return dict(row, first_difference=first, native_decisions=len(native_events), native_seconds=seconds,
                python_event_sha256=sha256(json.dumps(python_events).encode()).hexdigest(),
                native_event_sha256=sha256(json.dumps(native_events).encode()).hexdigest())


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.is_file() else []


def append(path, value):
    with path.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(value, separators=(",", ":")) + "\n")


def run_all(name, jobs, requests, task):
    path = WORK / f"{name}.jsonl"
    hashes = fingerprints()
    if path.exists():
        raise ValueError(f"evidence already exists at {path.name}")
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for row in pool.map(task, requests):
            append(path, dict(row, schema="VF0001", fingerprints=hashes))


def step1(plan):
    start = monotonic()
    deadline = start + plan["first_step_seconds"]
    if not ENGINE.exists():
        ENGINE.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(BUILT_ENGINE, ENGINE)
    run_all("smoke", plan["jobs"], range(plan["smoke_seed"], plan["smoke_seed"] + plan["smoke_games"]),
            lambda seed: smoke(seed, deadline))
    print(f'Smoke {plan["smoke_games"]}/{plan["smoke_games"]}, zero synchronization fallbacks', flush=True)
    run_all("dark", plan["jobs"], range(plan["dark_games"]), lambda i: dark(plan["dark_seed"] + i, i))
    parity = rows(WORK / "dark.jsonl")
    if any(row["first_difference"] is not None or row["result"]["kind"] == "technical" for row in parity):
        raise ValueError("four-dark parity failed")
    print(f'Dark parity {len(parity)}/{plan["dark_games"]}, {sum(r["native_decisions"] for r in parity)} moves',
          flush=True)
    requests = [(plan["pilot_seed"] + i, mode) for i in range(plan["pilot_blocks"]) for mode in LINEUPS]
    run_all("pilot", plan["jobs"], requests, lambda request: run_native(*request, deadline))
    if monotonic() > deadline:
        raise TimeoutError("VF step 1 exceeded its budget")
    append(WORK / "timing.jsonl", {"stage": "step1", "seconds": monotonic() - start})


def comparison_plan(plan):
    pilot = rows(WORK / "pilot.jsonl")
    expected = [(plan["pilot_seed"] + i, mode) for i in range(plan["pilot_blocks"]) for mode in LINEUPS]
    if [(int(row["seed"]), row["mode"]) for row in pilot] != expected:
        raise ValueError("VF measured pilot is incomplete")
    hashes = harness_fingerprints(fingerprints())
    if any(row["schema"] != "VF0001" or harness_fingerprints(row["fingerprints"]) != hashes for row in pilot):
        raise ValueError("VF pilot fingerprints changed after measurement")
    observed = {mode: [row for row in pilot if row["mode"] == mode] for mode in LINEUPS}
    deviations = {mode: stdev((lo + hi) / (2 * count) for lo, hi, count in layout_deltas(blocks, False))
                  for mode, blocks in observed.items()}
    target = ceil((1.96 * max(deviations.values()) / (plan["equivalence_pp"] / 100)) ** 2)
    # A second per-lineup leg consumes another block's worth of work. Reserve
    # time for queue startup, process load variance, and both lock boundaries.
    seconds_per_layout = sum(max(row["seconds"] for row in blocks) for blocks in observed.values())
    capacity = int(0.8 * plan["comparison_seconds"] * plan["jobs"] / seconds_per_layout)
    blocks = min(capacity, max(plan["minimum_blocks"], target))
    if blocks < plan["minimum_blocks"]:
        raise ValueError(f"pilot projects only {capacity} layouts within VF lock budget")
    holds = ceil(plan["comparison_seconds"] / plan["hold_seconds"])
    return dict(blocks=blocks, target=target, capacity=capacity, hold_count=holds,
                pilot_sd=deviations, seconds_per_layout=seconds_per_layout)


def compare(plan, hold):
    start = monotonic()
    path = WORK / "comparison-plan.jsonl"
    schedule = comparison_plan(plan)
    if not path.exists() and hold == 0:
        append(path, schedule)
    if rows(path) != [schedule] or not 0 <= hold < schedule["hold_count"]:
        raise ValueError("invalid or changed VF comparison plan")
    n, k = schedule["blocks"], schedule["hold_count"]
    first = plan["confirmation_seed"]
    requests = [(first + i, mode) for i in range(n * hold // k, n * (hold + 1) // k) for mode in LINEUPS]
    print(f'Comparison hold {hold + 1}/{k}, {len(requests)} lineup blocks, plan {schedule}', flush=True)
    name = f"comparison-{hold}"
    run_all(name, plan["jobs"], requests, lambda request: run_native(*request, start + plan["hold_seconds"] - 5))
    elapsed = monotonic() - start
    append(WORK / "timing.jsonl", {"stage": name, "seconds": elapsed})
    print(f'Comparison hold {hold + 1}/{k} completed in {elapsed:.3f}s', flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "step1", "compare"))
    parser.add_argument("--hold", type=int)
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    plan = config()
    if args.stage == "build":
        build()
    elif args.stage == "step1":
        step1(plan)
    else:
        compare(plan, args.hold)


if __name__ == "__main__":
    main()

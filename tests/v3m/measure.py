"""Run the V3M panels in the ticket's build directory."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import subprocess
import sys
from time import monotonic


TESTS = Path(__file__).resolve().parents[1]
ROOT = TESTS.parent
WORK = ROOT / "build/v3m"
CONFIG = ROOT / "config/v3m-full-error-map.json"
sys.path.insert(0, str(TESTS / "mr"))
import run as mr

mr.WORK = WORK / "mr"
mr.PLAN = CONFIG
mr.ENGINE = mr.WORK / "review.exe"
mr.DEPS = mr.WORK / "dependencies.json"


def load_module(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eg = load_module("eg_run", TESTS / "eg/run.py")
eg.WORK = WORK / "eg"
eg.EXE = eg.WORK / "eg_endgame_ladder.exe"
mr_verify = load_module("mr_verify", TESTS / "verify/mr-move-review.py")
LEVELS = (1, 2, 3)


def settings():
    cfg = mr.settings()
    if (cfg["policies"] != ["v3-native", "heuristic-3-all"] or cfg["ladder_positions"] != 50
            or cfg["ladder_block_games"] <= 0 or cfg["scan_first_seed"] + cfg["scan_layouts"]
            > cfg["ladder_first_seed"] or eg.digest(eg.V3) != eg.V3_FINGERPRINT):
        raise ValueError("V3M settings or frozen v3 fingerprint differ")
    return cfg


def eg_inputs():
    paths = (CONFIG, eg.EXE, eg.CONFIG, TESTS / "eg/run.py", TESTS / "eg/ladder.cpp",
             TESTS / "eg/measurement.h", TESTS / "v3m/native.h", Path(__file__))
    return {path.relative_to(ROOT).as_posix(): eg.digest(path) for path in paths}


def ladder(cfg, start):
    path = eg.WORK / "games.jsonl"
    inputs = eg.WORK / "inputs.json"
    hashes = eg_inputs()
    if inputs.exists() and mr.read(inputs) != hashes:
        raise ValueError("EG resume inputs changed")
    if not inputs.exists():
        eg.atomic(inputs, hashes)
    games = mr.rows(path)
    counts = Counter(row["tier"] for game in games for row in game["roots"])
    budget = cfg["max_block_seconds"]
    deadline = start + budget - 3
    seed = cfg["ladder_first_seed"] + len(games)
    policy = cfg["policies"][0]

    def play(index):
        seconds = deadline - monotonic()
        if seconds > 1:
            try:
                return eg.collect(index, False, -1, seconds, policy, policy, None)
            except subprocess.TimeoutExpired:
                return None
        return None

    with ThreadPoolExecutor(max_workers=cfg["threads"]) as pool:
        stop = seed + cfg["ladder_block_games"]
        while seed < stop and min(counts[tier] for tier in LEVELS) < cfg["ladder_positions"]:
            batch = list(pool.map(play, range(seed, min(seed + cfg["threads"], stop))))
            for game in batch:
                if game is None:
                    break
                mr.append(path, (game,))
                counts.update(row["tier"] for row in game["roots"])
                seed += 1
            if None in batch:
                break
    mr.append(eg.WORK / "blocks.jsonl", ({"seconds": monotonic() - start,
                                        "games": seed - cfg["ladder_first_seed"]},))
    print(f"EG games={seed - cfg['ladder_first_seed']} levels={[counts[tier] for tier in LEVELS]}")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "pilot", "project", "scan", "ladder"))
    stage = parser.parse_args().stage
    started = monotonic()
    cfg = settings()
    if stage == "build":
        mr.build()
        eg.build(native=True)
        eg.fixtures()
    elif stage == "project":
        from types import SimpleNamespace

        result = mr_verify.verify(cfg, SimpleNamespace(project=True, write=False))
        print(result["gates"], result.get("projection"))
        return 0 if result["passed"] else 1
    elif stage == "ladder":
        ladder(cfg, started)
    else:
        mr.run(stage, cfg, started)


if __name__ == "__main__":
    raise SystemExit(main())

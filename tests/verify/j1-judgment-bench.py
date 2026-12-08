"""Verify the available J1 runner gates after tools/build.ps1 under the CPU lock."""

from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from frozen_gates import fixture_result, frozen_gates
from j1_bench import POLICIES, WORK, digest, read
from run_job_test import RunnerTest


def study_gate():
    if not (WORK / "aggregate.json").is_file():
        return False, {}
    result = read(WORK / "aggregate.json")
    roots, labels = [read(WORK / f"{name}.json") for name in ("roots", "labels")]
    panel = read(WORK / "panel.json")
    summary = {key: result[key] for key in ("root_sha256", "label_sha256", "scans", "roots_by_class")}
    expected_scans = sum(max(0, (game[-1]-1)//5-3) for game in panel["games"].values())
    classes = Counter(kind for _, _, kind, _, _ in roots["roots"])
    tactical = {(game, ply) for game, ply, kind, _, _ in roots["roots"] if kind == "tactical"}
    limits = dict(tactical=roots["cap"], bomb=2, quiet=2)
    by_game = Counter((game, kind) for game, _, kind, _, _ in roots["roots"])
    passes = (digest(WORK / "roots.json") == result["root_sha256"] == labels["root_sha256"]
              and digest(WORK / "labels.json") == result["label_sha256"]
              and roots["header"] == panel["header"] == result["panel"]
              and expected_scans == result["scans"]
              and set(result["policies"]) == set(POLICIES)
              and set(result["decisions"]) == set(POLICIES)
              and roots["cap"] in (2, 4)
              and classes == result["roots_by_class"]
              and all(n <= limits[kind] for (_, kind), n in by_game.items())
              and all(n == len(roots["roots"]) for n in result["decisions"].values())
              and len({(game, ply) for game, ply, _, _, _ in roots["roots"]}) == len(roots["roots"])
              and bool(tactical) and len(tactical) == len(labels["rows"])
              and tactical == {(game, ply) for game, ply, *_ in labels["rows"]})
    return passes, summary


def main():
    started = perf_counter()
    faults = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RunnerTest))
    checks = frozen_gates()
    bb = fixture_result("bb_isolation.exe")
    frozen = {name: row["pass"] for name, row in checks.items()}
    isolated = bb["pass"] and "hidden swaps 16/16 and positive controls 16/16" in bb.get("output", "")
    judged, evidence = study_gate()
    gates = dict(j1a_faults=faults.wasSuccessful(), frozen=len(frozen) == 11 and all(frozen.values()),
                 bb_isolation=isolated, j1b=judged)
    print(json.dumps(dict(gates=gates, frozen=frozen, fault_tests=faults.testsRun,
                          seconds=perf_counter()-started, **evidence), sort_keys=True))
    return int(not all(gates.values()))


if __name__ == "__main__":
    sys.exit(main())

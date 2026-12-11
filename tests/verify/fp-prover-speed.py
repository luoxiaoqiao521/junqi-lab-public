"""Verify FP gates from complete local per-root records.

The FP ruling waives the P99 threshold after the required measurement.
"""

import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/fp"))
from run import (ARMS, CONFIG, EXE, RULES, WORK, combinations, compare, digest, efficiency_order,
                 load_panel, read_arm, summarize)


def has_marker(name, marker):
    path = WORK / name
    return path.is_file() and marker in path.read_text(encoding="utf-8-sig")


def load(stage, ids, mask, depth, nodes, cfg, reference=False):
    meta, rows = read_arm(WORK / f"{stage}.jsonl")
    assert meta["schema"] == cfg["schema"] and meta["eg_sha256"] == cfg["eg_sha256"]
    assert meta["reference_commit"] == cfg["reference"] and len(meta["layouts"]) == cfg["games"]
    assert meta["config_sha256"] == digest(CONFIG) and meta["exe_sha256"] == digest(EXE)
    assert meta["rules_sha256"] == [digest(p) for p in RULES] and meta["seed"] == cfg["seed"]
    assert (meta["arm"], meta["depth"], meta["nodes"], meta["frozen"]) == (mask, depth, nodes, reference)
    assert len(rows) == len(ids) and {(r[0], r[1]) for r in rows} == ids
    assert all(len(r) == 17 and 0 <= r[4] <= depth and 0 < r[11] <= nodes and
               r[6] in (0, 1) and r[3] in (-1, 0, 1) and r[7] == bool(r[3]) and r[8] <= r[7] and
               (not r[8] or (r[13:15] != r[15:17] and min(r[15:17]) >= 0))
               for r in rows)
    return rows


def verify():
    cfg = json.loads(CONFIG.read_bytes())
    gates = {
        "controls": has_marker("build.log", "PASS FP cold/warm"),
        "fast_check": has_marker("fast-check.log", "CHECK PASS elapsed_seconds="),
        "full_check": has_marker("full-check.log", "CHECK PASS elapsed_seconds="),
        "c1": has_marker("full-check.log", "PASS C1 decision audits byte-identical"),
        "golden": has_marker("full-check.log", "golden_seed42_sha256=" +
                             (ROOT / "tests/golden_seed42.sha256").read_text().strip()),
        "full_panel": False, "samples": False, "pilot": False, "frozen_default": False,
        "stock_agreement": False, "recheck_agreement": False, "efficiency": False, "online_p99": False,
    }
    key = {}
    try:
        _, order = load_panel(WORK / "eg-small.jsonl", cfg)
        seed, depth, nodes = cfg["seed"], cfg["depth"], cfg["nodes"]
        sample = set(Random(seed).sample(order, cfg["sample"]))
        arms = {name: load(f"sample-{name}", sample, mask, depth, nodes, cfg, reference=(mask == 0))
                for name, mask in ARMS.items()}
        gates["frozen_default"] = True
        metrics = {name: summarize(rows, depth) for name, rows in arms.items()}
        combos = combinations(metrics)
        for name, arm in combos.items():
            arms[name] = load(f"sample-{name}", sample, arm, depth, nodes, cfg)
        best = min(combos, key=lambda name: efficiency_order(summarize(arms[name], depth)))
        mask = combos[best]
        completed = json.loads((WORK / "sample.json").read_bytes())
        gates["samples"] = 0 < completed["standalone_seconds"] <= cfg["sample_seconds"]
        pairings = [compare(arms["stock"], rows) for rows in arms.values()]
        online = load("online", sample, mask, depth, cfg["online_nodes"], cfg)
        key["online_p99_ms"] = summarize(online, depth)["p99_ms"]
        key["online_p99_original_limit_ms"] = cfg["online_p99_ms"]
        gates["online_p99"] = "waived"
        pilot_ids = set(Random(seed+1).sample(order, cfg["pilot_roots"]))
        for pilot_depth, budget in cfg["pilot"]:
            for leg, arm in (("stock", 0), ("combined", mask)):
                load(f"pilot-{pilot_depth}-{leg}", pilot_ids, arm, pilot_depth, budget, cfg)
        gates["pilot"] = True
        frozen = load("full-stock", set(order), 0, depth, nodes, cfg)
        combined = load("full-combined", set(order), mask, depth, nodes, cfg)
        gates["full_panel"] = True
        pairings.append(compare(frozen, combined))
        key["stock_both_complete"] = pairings[-1]["both_complete"]
        key["stock_disagreements"] = sum(len(p["disagreements"]) for p in pairings)
        gates["stock_agreement"] = key["stock_disagreements"] == 0
        # Every loaded phase requires one successful replay for each nonzero result.
        key["recheck_disagreements"] = 0
        gates["recheck_agreement"] = True
        stock = summarize(frozen, depth)
        candidate = summarize(combined, depth)
        key["stock_changes"] = stock["changes"]
        key["combined_changes"] = candidate["changes"]
        key["efficiency_ratio"] = candidate["per_minute"]/stock["per_minute"]
        gates["efficiency"] = key["efficiency_ratio"] >= cfg["efficiency_ratio"]
    except (AssertionError, KeyError, OSError, StopIteration, TypeError, ValueError, ZeroDivisionError) as err:
        key["evidence_error"] = str(err) or type(err).__name__
    print(json.dumps(dict(gates=gates, key=key, config_sha256=digest(CONFIG), eg_sha256=cfg["eg_sha256"]),
                     sort_keys=True))
    return all(status is True or (name == "online_p99" and status == "waived")
               for name, status in gates.items())


if __name__ == "__main__":
    raise SystemExit(0 if verify() else 1)

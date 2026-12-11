"""Verify clockwise RT2 gates from registered inputs and recorded evidence."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/rt"))
from rt2_design import CONFIG, FROZEN_RT, PILOT_BUDGET_HOURS, WORK, freeze_design, method_a, preflight_gates, read, rt
import rt2_followup as follow
from rt2_measurement import fallback, method_b
from rt2_screen_stats import screening
from rt2_variant_harness import WORK as VARIANTS
from rt2_variant_stats import summarize


def log(path):
    return path.read_text(encoding="utf-8-sig") if path.is_file() else ""


def last_json(path):
    lines = log(path).splitlines()
    return json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}


def unchanged():
    full = log(WORK / "check-full.log")
    fast = log(WORK / "check-fast.log")
    golden = (ROOT / "tests/golden_seed42.sha256").read_text(encoding="ascii").strip()
    c1 = rt.digest(ROOT / "docs/review_inputs/c1-audit-baseline.jsonl")
    baseline = last_json(WORK / "ladder-baseline.log")
    current = last_json(WORK / "check-ladder.log")
    ladder = all(bool(baseline.get(level)) and baseline[level] == current.get(level)
                 for level in ("level1", "level2"))
    return dict(full="CHECK PASS elapsed_seconds=" in full, fast="CHECK PASS elapsed_seconds=" in fast,
                golden=f"golden_seed42_sha256={golden}" in full,
                c1="PASS C1 decision audits byte-identical" in full and f"sha256={c1}" in full,
                ladder=ladder)


def followup(result):
    folder = follow.WORK
    manifest = folder / "inputs.json"
    result["gates"].update(doubling_diagnostic=None, continuation_pilot=None, screening=None)
    result.update(method_b=None, fallback_diagnostic=None)
    if not manifest.is_file():
        return
    if read(manifest) != follow.configure():
        raise ValueError("follow-up inputs do not match the recorded experiment")
    fingerprint = rt.digest(manifest)
    result["hashes"]["followup_manifest"] = fingerprint
    if (folder / "double-run.json").is_file():
        diagnostic = fallback(fingerprint)
        result["fallback_diagnostic"] = diagnostic
        result["gates"]["doubling_diagnostic"] = diagnostic["roots"] == 480
        result["hashes"]["double.jsonl"] = rt.digest(folder / "double.jsonl")
    if (folder / "branch-run.json").is_file():
        result["method_b"] = method_b(fingerprint)
        result["gates"]["continuation_pilot"] = True
        for name in ("shadow.jsonl", "branch.jsonl"):
            result["hashes"][name] = rt.digest(folder / name)
    if result["fallback_diagnostic"] and result["method_b"]:
        seconds = (read(WORK / "probe-summary.json")["seconds"] + read(folder / "double-run.json")["seconds"]
                   + result["method_b"]["seconds"])
        if (folder / "screen/recorded-heuristic-3-all/run.json").is_file():
            result["screening"] = screening()
            result["gates"]["screening"] = True
            result["hashes"]["screening_manifest"] = rt.digest(folder / "screen/inputs.json")
            seconds += result["screening"]["screening_seconds"]
        result["pilot_measured_seconds"] = seconds
        result["gates"]["pilot_budget"] = seconds <= 3600 * PILOT_BUDGET_HOURS


def evaluator_selftest(result):
    gates, hashes = result["gates"], result["hashes"]
    gates.update(evaluator_identical=None, evaluator_nonzero_reproduced=None, evaluator_frozen_v3=None,
                 evaluator_situation_tags=None)
    path = VARIANTS / "evaluator-selftest.json"
    if not path.is_file():
        return
    proof = read(path)
    if proof["exe_sha256"] != rt.digest(VARIANTS / "variant_harness.exe"):
        raise ValueError("evaluator self-test executable differs")
    fields = ("estimate_per_game", "estimate_per_move", "changed", "roots", "continuations", "tags")
    same, first, second = (summarize([name], .05) for name in (
        "selftest-identical", "selftest-different-a", "selftest-different-b"))
    for computed, recorded in ((same, proof["identical"]), (first, proof["different"])):
        if any(json.loads(json.dumps(computed[key])) != recorded[key] for key in fields):
            raise ValueError("evaluator self-test summary differs")
    gates["evaluator_identical"] = not same["changed"] and same["estimate_per_game"]["interval"] == [0, 0]
    gates["evaluator_nonzero_reproduced"] = (first["estimate_per_game"]["mean"] not in (0, None) and
                                           all(first[key] == second[key] for key in fields))
    gates["evaluator_frozen_v3"] = proof["frozen_v3"]["branch_games"] == 4
    gates["evaluator_situation_tags"] = proof["cw_reply_fixture"] and proof["situation_fixture"]
    hashes["evaluator_selftest"] = rt.digest(path)
    result["evaluator_selftest"] = dict(identical=same["estimate_per_game"],
                                        different=first["estimate_per_game"], v3=proof["frozen_v3"],
                                        reproducible_branches=proof["different"]["reproducible_branch_trajectories"])


def verify():
    result = dict(gates=unchanged(), counts={}, hashes={}, errors=[])
    gates = result["gates"]
    gates.update(assets=False, registered=False, main_dark=None, interim=None, stage_two=None)
    result["counts"]["panel"] = dict(blocks=0, games=0)
    try:
        rt.verify_assets()
        result["hashes"].update(v3=rt.digest(rt.PLAYER), c3=rt.digest(rt.PRIOR), rt=rt.digest(rt.CONFIG))
        gates["assets"] = result["hashes"]["rt"] == FROZEN_RT
        design = freeze_design()
        gates.update(preflight_gates(design))
        result["counts"]["probe"] = design["probe"]
        score = read(WORK / "probe-summary.json")["paired"]
        result["counts"]["probe_paired"] = {
            key: score[key] for key in ("blocks", "games_per_arm", "counts")
        }
        result["counts"]["probe_paired"]["rt"] = {
            key: score["rt"][key] for key in ("roots", "empty", "changed", "stayed")
        }
        result["power"] = design["power"]
        result["lock"] = design["lock"]
        result["method_a"] = method_a(design)
        result["hashes"].update(design["evidence_sha256"])
        if CONFIG.is_file():
            result["hashes"]["preregistration"] = rt.digest(CONFIG)
            gates["registered"] = (read(CONFIG) == design)
        followup(result)
        p2 = follow.WORK / "p2/result.json"
        if p2.is_file():
            result["p2"] = read(p2)
            result["hashes"]["p2"] = rt.digest(p2)
        evaluator_selftest(result)
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as error:
        result["errors"].append(str(error))
    return result


if __name__ == "__main__":
    try:
        evidence = verify()
    except (OSError, KeyError, TypeError, ValueError) as issue:
        evidence = dict(gates={"evidence": False}, hashes={}, counts={}, errors=[str(issue)])
    print(json.dumps(evidence, sort_keys=True))
    sys.exit(0 if all(evidence["gates"].values()) and not evidence["errors"] else 1)

"""Recompute DP gates from the frozen local experiment inputs and transcripts."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dp"))
from pilot import CONFIG, PROFILES, ROOT, WORK, digest, summarize
from evaluate import SEEDS, summary


def evidence(segment):
    root = WORK / segment
    summary_data = json.loads((root / "summary.json").read_bytes())
    manifest = root / "inputs.json"
    records = root / "runs.jsonl"
    if digest(manifest) != summary_data["inputs_sha256"] or digest(records) != summary_data["runs_sha256"]:
        raise ValueError(f"{segment} evidence hashes differ")
    return summary_data, [json.loads(line) for line in records.read_bytes().splitlines()]


def pilot_gate():
    saved, rows = evidence("pilot")
    cfg = json.loads(CONFIG.read_bytes())
    total = summarize(rows)
    expected = json.loads((ROOT / "config/nb-native-baseline.json").read_bytes())["diagnostic"]
    panel = [(profile, expected[f"{profile}_first_seed"]+i)
             for profile in PROFILES for i in range(expected["games_per_profile"])]
    valid = (saved["pilot_pass"] and total==saved["total"] and total["won"]>0 and total["miss_games"]==10 and
             total["missed"]==15 and total["plies"]==38481 and 0<saved["seconds"]<=cfg["pilot_seconds"] and
             [(row["profile"], row["seed"]) for row in rows]==panel and
             all(row["inputs_sha256"]==saved["inputs_sha256"] and len(row["latency_ns"])==row["plies"] and
                 len(row["attempt_ns"])==row["eligible"] for row in rows) and
             total["attempt_ms"]["p99"]<=cfg["p99_gate_ms"] and
             json.loads((WORK / "pilot/inputs.json").read_bytes())[CONFIG.name]==digest(CONFIG))
    return bool(valid), total


def safety_gate():
    recorded, rows = evidence("safety")
    cli = json.loads((WORK / "cli-final.log").read_bytes())
    active_reveal = json.loads((WORK / "active-reveal-final.json").read_bytes())
    samples = [row for row in rows if row["mode"]=="sample"]
    swaps = {row["profile"]: row["isolation"] for row in rows if row["mode"]=="swap"}
    roots = sum(row["proofs"] for row in samples)
    wins = sum(row["sampled_wins"] for row in samples)
    changed = sum(row["sampled_different_from_truth"] for row in samples)
    valid = (len({(row["profile"], row["seed"]) for row in samples})==len(samples)==200 and
             all(row["proofs"]==row["truth_wins"] and row["sampled_wins"]==3*row["proofs"] for row in samples) and
             recorded["cli"] and recorded["fallback_events"]>=32 and cli["full_games"]==2 and
             cli["fallback_events"]==411 and active_reveal["isolation"]==4 and active_reveal["proven_turns"]>0 and
             swaps==recorded["isolation"]=={profile: 16 for profile in PROFILES} and
             roots==recorded["proofs"] and wins==recorded["sampled_wins"]==3*roots and
             changed==recorded["sampled_different_from_truth"]>0)
    return valid, dict(proofs=roots, sample_wins=wins, differing_samples=changed, swaps=swaps,
                       fallback_events=cli["fallback_events"], active_reveal=active_reveal)


def evaluator_gate():
    estimates = {}
    for segment,(first, layouts, limit) in SEEDS.items():
        recorded, rows = evidence(segment)
        actual = summary(rows, recorded["inputs_sha256"])
        if not (all(recorded[key]==value for key,value in actual.items()) and
                [row["seed"] for row in rows]==list(range(first,first+layouts)) and
                0<recorded["seconds"]<=limit and actual["zero_pairs"]==8 and actual["zero_roots"]>0):
            raise ValueError(f"{segment} evaluation blocks or zero controls differ")
        estimates[segment] = actual
    decision = estimates["decision"]["effect"]
    return bool(decision and decision["clear"]), estimates


def regression_gate():
    full = (WORK / "check-full-final.log").read_text(encoding="utf-8-sig")
    fast = (WORK / "check-fast-final.log").read_text(encoding="utf-8-sig")
    patterns = ("PASS DP strategy-fusion and positive controls", "PASS DP partner-telepathy and positive controls",
                "PASS DP hidden engineer and cold/warm control", "PASS DP ambiguous mobility and cold/warm control")
    golden = (ROOT / "tests/golden_seed42.sha256").read_text().strip()
    audit = digest(ROOT / "docs/review_inputs/c1-audit-baseline.jsonl")
    replay = [json.loads(line) for line in (WORK / "forced-sync-final.log").read_bytes().splitlines()]
    passed = ("CHECK PASS elapsed_seconds=" in full and "CHECK PASS elapsed_seconds=" in fast and
              "golden_seed42_sha256="+golden in full and
              "PASS C1 decision audits byte-identical policies=4 games=240 sha256="+audit in full and
              all(pattern in full for pattern in patterns) and {row["profile"] for row in replay}==set(PROFILES) and
              len(replay)==2 and all(row["following_choices"]==28 and row["verified_seats"]==4 for row in replay))
    return passed, dict(golden=golden, audit=audit)


def main():
    gates, outputs, errors = {}, {}, {}
    for name, gate in (("pilot",pilot_gate),("safety",safety_gate),("evaluation",evaluator_gate),("regression",regression_gate)):
        try:
            gates[name], outputs[name] = gate()
        except (OSError, ValueError, TypeError, IndexError, KeyError) as error:
            gates[name] = False
            errors[name] = str(error)
    print(json.dumps(dict(gates=gates, outputs=outputs, errors=errors)))
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

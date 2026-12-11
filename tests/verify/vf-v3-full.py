"""Verify VF smoke, parity, paired evidence, and ticketed checks."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vf"))
from estimate import estimates, outcome
from run import (BUILT_ENGINE, DARK_OBS, LINEUPS, ROOT, RULES, WORK, comparison_plan, config,
                 digest, fingerprints, harness_fingerprints, rows)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_games(plan, hashes):
    smoke = rows(WORK / "smoke.jsonl")
    require(len(smoke) == plan["smoke_games"], "missing smoke games")
    require({int(row["seed"]) for row in smoke} == set(range(plan["smoke_seed"], plan["smoke_seed"] + len(smoke)))
            and len({row["layout"] for row in smoke}) == len(smoke), "wrong smoke seeds or duplicate layouts")
    for row in smoke:
        require(row["mode"] == "smoke" and row["fingerprints"] == hashes and row["schema"] == "VF0001"
                and row["sync_fallbacks"] == 0 and row["smoke"]["result"] in (1, 2, 3)
                and len(row["production_log_sha256"]) == 64 and row["smoke"]["plies"] > 0,
                "smoke metadata, termination or synchronization gate failed")
    dark = rows(WORK / "dark.jsonl")
    require(len(dark) == plan["dark_games"] and {row["seed"] for row in dark} ==
            set(range(plan["dark_seed"], plan["dark_seed"] + len(dark))), "wrong four-dark seeds")
    for row in dark:
        require(row["profile"] == "dark" and row["fingerprints"] == hashes and row["schema"] == "VF0001"
                and row["first_difference"] is None and all(row["decisions"])
                and row["native_decisions"] == sum(row["decisions"]) and row["result"]["kind"] != "technical"
                and row["native_event_sha256"] == row["python_event_sha256"], "four-dark parity gate failed")
    return dict(smoke_games=len(smoke), smoke_plies=sum(row["smoke"]["plies"] for row in smoke),
                parity_games=len(dark), parity_plies=sum(row["native_decisions"] for row in dark))


def validate_pair(pair):
    for arm in ("baseline", "native"):
        outcome(pair[arm], pair["focal"])
    divergence = pair["divergence"]
    if divergence is None:
        require(pair["baseline"] == pair["native"], "no-divergence pair drifted")
        return
    for key in ("old", "new"):
        require(len(divergence[key]) == 2 and all(0 <= node < 129 for node in divergence[key]),
                "bad divergence move")
    require(divergence["old"] != divergence["new"] and 0 <= divergence["ply"] <
            min(pair["baseline"]["plies"], pair["native"]["plies"], divergence["one_move"]["plies"]),
            "invalid first-divergence point")
    outcome(divergence["one_move"], pair["focal"])


def validate_comparison(plan, hashes):
    schedule = comparison_plan(plan)
    require(rows(WORK / "comparison-plan.jsonl") == [schedule], "missing or changed confirmation schedule")
    holds = list(range(schedule["hold_count"]))
    timing = rows(WORK / "timing.jsonl")
    require([row["stage"] for row in timing] == ["step1", *(f"comparison-{i}" for i in holds)]
            and 0 < timing[0]["seconds"] <= plan["first_step_seconds"]
            and all(0 < row["seconds"] <= plan["hold_seconds"] for row in timing[1:])
            and sum(row["seconds"] for row in timing[1:]) <= plan["comparison_seconds"], "time gate failed")
    evidence = [row for index in holds for row in rows(WORK / f"comparison-{index}.jsonl")]
    seeds = list(range(plan["confirmation_seed"], plan["confirmation_seed"] + schedule["blocks"]))
    require([(int(row["seed"]), row["mode"]) for row in evidence] ==
            [(seed, lineup) for seed in seeds for lineup in LINEUPS], "confirmation coverage mismatch")
    layout_by_seed = {}
    for block in evidence:
        require(block["schema"] == "VF0001" and harness_fingerprints(block["fingerprints"]) ==
                harness_fingerprints(hashes) and 0 <= block["first"] < 4,
                "comparison metadata mismatch")
        layout = block["layout"], block["first"]
        require(layout_by_seed.setdefault(block["seed"], layout) == layout, "lineups used different openings")
        require([pair["focal"] for pair in block["seats"]] == list(range(4)), "incomplete focal seat rotation")
        for pair in block["seats"]:
            validate_pair(pair)
    earlier = {row["layout"] for stage in ("smoke", "pilot") for row in rows(WORK / f"{stage}.jsonl")}
    layouts = {value[0] for value in layout_by_seed.values()}
    require(len(layouts) == len(seeds) and not layouts & earlier, "confirmation layout reused")
    estimates_by_lineup = {lineup: estimates([row for row in evidence if row["mode"] == lineup], plan)
                           for lineup in LINEUPS}
    return dict(schedule=schedule, timing=timing, lineups=estimates_by_lineup)


def validate_checks():
    logs = [WORK / f"check-{kind}.log" for kind in ("full", "fast")]
    for log in logs:
        require("CHECK PASS elapsed_seconds=" in log.read_text(encoding="utf-8-sig"), f"missing check gate {log.name}")
    full = logs[0].read_text(encoding="utf-8-sig")
    golden = (ROOT / "tests/golden_seed42.sha256").read_text(encoding="utf8").strip()
    require(f"golden_seed42_sha256={golden}" in full and "PASS C1 decision audits byte-identical" in full,
            "missing golden or C1 byte-identity evidence")
    receipt = ROOT / "docs/REPORTS/vf-v3-full.md"
    require("| P13 |" in receipt.read_text(encoding="utf8"), "missing P13 ledger row")
    for flag, path in [("--receipt", receipt), *(("--log", log) for log in logs)]:
        subprocess.run([sys.executable, ROOT / "tools/agent_lint.py", flag, path], cwd=ROOT, check=True)
    subprocess.run([sys.executable, ROOT / "tools/check_scope.py", "--ticket", "vf-v3-full"], cwd=ROOT, check=True)


def validate_admission():
    subprocess.run([BUILT_ENGINE, "has-policy", "v3-native"], cwd=ROOT, check=True, timeout=10)
    cases = [("simulate-dual", "v3-native"), ("simulate-single", "v3-native"),
             ("simulate-full", "v3-native-proof", ROOT / "config/dp-dark-proof.json")]
    with TemporaryDirectory(prefix="admission-", dir=WORK) as folder:
        smoke = rows(WORK / "smoke.jsonl")[0]
        replay = Path(folder) / "full.jsonl"
        subprocess.run([BUILT_ENGINE, "simulate-full", smoke["seed"], replay, RULES, DARK_OBS, "v3-native"],
                       cwd=ROOT, check=True, capture_output=True, timeout=10)
        require(digest(replay) == smoke["production_log_sha256"], "current build changed full smoke replay")
        for i, (mode, *policy) in enumerate(cases):
            result = subprocess.run([BUILT_ENGINE, mode, "1", Path(folder) / f"{i}.jsonl", RULES, DARK_OBS, *policy],
                                    cwd=ROOT, capture_output=True, timeout=10)
            require(result.returncode == 1 and b"v3-native requires a private build" in result.stderr,
                    f"private policy acceptance changed unexpectedly for {mode} {policy[0]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--estimates", action="store_true", help="summarize data before the receipt and full checks")
    args = parser.parse_args()
    plan, hashes = config(), fingerprints()
    summary = dict(validate_games(plan, hashes), **validate_comparison(plan, hashes))
    print(json.dumps(summary, indent=2), flush=True)
    if args.estimates:
        return
    validate_admission()
    validate_checks()
    require(all(lineup[mode]["status"] != "inconclusive"
                for lineup in summary["lineups"].values() for mode in ("whole", "divergence")),
            "one or more 95% intervals neither exclude zero nor fit within two percentage points")
    print("PASS all VF gates")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from None

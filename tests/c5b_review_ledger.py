"""Restore review statistics from the frozen C5 four-dark trajectory panel."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import mean
import subprocess
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
SEEDS = range(900000, 900060)
POLICIES = {"flag-route": 17877, "flag-route-evidence": 17644}


def game_path(workspace, policy, seed):
    return workspace / "trajectories" / policy / f"{seed}.jsonl"


def verify_panel(workspace):
    rules = json.loads((ROOT/"config/ruleset-selfplay.json").read_bytes())
    observation = json.loads((ROOT/"config/observation.json").read_bytes())
    for policy, expected in POLICIES.items():
        plies = 0
        for seed in SEEDS:
            with game_path(workspace, policy, seed).open("rb") as source:
                header = json.loads(next(source))
                if header["seed"] != str(seed) or header["policy"] != policy or "review_version" in header:
                    raise ValueError("wrong frozen trajectory provenance")
                if header["rules"] != rules or header["observation"] != observation:
                    raise ValueError("frozen trajectory rules or visibility differ")
                plies += sum(1 for _ in source) - 1
        if plies != expected:
            raise ValueError(f"trajectory gate failed: {policy}: {plies} != {expected}")
        print(f"PASS trajectory gate {policy} plies={plies}", flush=True)


def tally(counts, item):
    tags = {
        "gap": item["gap_targets"] > 0,
        "planning": item["planning_error"],
        "uncertainty": item["uncertainty_cost"],
    }
    counts["decisions"] += 1
    counts["gap_targets"] += item["gap_targets"]
    counts["extra_rank_bits"] += item["extra_rank_bits"]
    for name, marked in tags.items():
        counts[name] += marked
        counts[f"idle_{name}"] += marked and item["purposeless"]
    counts["idle"] += item["purposeless"]
    counts["untagged"] += not any(tags.values())
    counts["idle_untagged"] += not any(tags.values()) and item["purposeless"]
    counts["human"] += item["human_planning_error"]
    counts["stock"] += item["stock_planning_error"]
    counts["disagreement"] += item["human_planning_error"] != item["stock_planning_error"]
    counts["gap_and_planning"] += tags["gap"] and tags["planning"]
    counts["oracle_eligible"] += item["oracle_eligible"]
    counts["public_singletons"] += item["public_singletons"]
    counts["oracle_public"] += item["public_value_preserving"] is not None
    counts["oracle_public_loss"] += item["public_value_preserving"] is False
    counts["oracle_truth"] += item["value_preserving"] is not None
    counts["oracle_truth_loss"] += item["value_preserving"] is False
    counts["flag_" + item["flag_plan"]] += 1
    counts["planning_flag_regression"] += tags["planning"] and item["flag_plan"] == "regression"
    for timing in ("before", "after"):
        counts[f"mine_clear_{timing}"] += item[f"mine_clear_routes_{timing}"] > 0
        for role, bit in (("engineer", 1), ("bomb", 2), ("other", 4)):
            counts[f"role_{role}_{timing}"] += bool(item[f"roles_{timing}"] & bit)
    if item["mine_attacker"] != "none":
        counts[f"mine_{item['mine_attacker']}_{item['mine_hit']}"] += 1


def read_review(path, policy, seed):
    counts, keys = Counter(), []
    public_trace = sha256()
    with path.open(encoding="utf-8") as source:
        header = json.loads(next(source))
        if header["policy"] != policy or header["seed"] != str(seed) or "review_taxonomy_prior_hash" not in header:
            raise ValueError("review provenance differs from the locked protocol")
        next(source)
        for index, line in enumerate(source):
            item = json.loads(line)["review_taxonomy"]
            if item["based_on_seq"] != index:
                raise ValueError("review annotation does not match the preceding frame")
            tally(counts, item)
            public_trace.update((item["position_key"] + "\n").encode("ascii"))
            if item["planning_error"]:
                keys.append(item["position_key"])
    return {"policy": policy, "seed": seed, "match_key":public_trace.hexdigest(),
            "counts": dict(counts), "planning_keys": keys}


def review_paths(args, stamp, policy, seed):
    folder = args.workspace / "reviews" / stamp / policy
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f"{seed}.jsonl"
    if not output.exists():
        temp = folder / f"{seed}.partial"
        temp.unlink(missing_ok=True)
        audit = subprocess.check_output(
            [args.engine, "review", game_path(args.workspace, policy, seed), temp, args.prior],
            text=True, encoding="utf-8",
        )
        if not audit.startswith("REPLAY PASS plies="):
            raise ValueError("native trajectory replay did not confirm verification")
        temp.replace(output)
    return output


def paired_gap(rows):
    by_key = {(row["policy"], row["seed"]):row["counts"] for row in rows}
    effects = []
    for seed in SEEDS:
        a, b = (by_key[(policy, seed)] for policy in POLICIES)
        effects.append(a["gap"]/a["decisions"] - b["gap"]/b["decisions"])
    rng = Random(12065824)
    draws = sorted(mean(rng.choices(effects,k=len(effects))) for _ in range(6000))
    return {"seed_blocks":len(effects),"mean":mean(effects),"interval":[draws[150], draws[5849]]}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=ROOT/"build/junqi.exe")
    parser.add_argument("--workspace", type=Path, default=ROOT/"build/c5b")
    parser.add_argument("--prior", type=Path, required=True)
    args = parser.parse_args()
    args.engine = args.engine.resolve()
    verify_panel(args.workspace)
    stamp = sha256(args.engine.read_bytes() + args.prior.read_bytes()).hexdigest()[:16]
    rows, totals, times = [], {}, {}
    for policy, expected in POLICIES.items():
        start = perf_counter()
        total = Counter()
        for index, seed in enumerate(SEEDS,1):
            row = read_review(review_paths(args,stamp,policy,seed),policy,seed)
            rows.append(row)
            total.update(row["counts"])
            if index%10==0:
                print(f"{policy} reviewed {index}/60",flush=True)
        if total["decisions"] != expected:
            raise ValueError("reviewed hand count differs from the restored panel")
        totals[policy] = dict(total)
        times[policy] = perf_counter()-start
    body = "".join(json.dumps({key:value for key,value in row.items() if key!="seed"},
                              sort_keys=True,separators=(",",":"))+"\n" for row in rows)
    ledger = args.workspace/"c5b-error-ledger.jsonl"
    ledger.write_bytes(body.encode("utf-8"))
    aggregate = {"counts":totals,"gap_paired":paired_gap(rows),"elapsed_seconds":times,
                 "ledger_sha256":sha256(ledger.read_bytes()).hexdigest()}
    (args.workspace/"summary.json").write_text(json.dumps(aggregate,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(aggregate),flush=True)


if __name__ == "__main__":
    main()

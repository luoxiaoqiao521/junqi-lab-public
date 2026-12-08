"""Run the native frozen-root gate and the same-seed follow-up panel."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from time import perf_counter

from c5b_review_ledger import POLICIES, ROOT, SEEDS, game_path, verify_panel
from p0_3_conversion import REPLAY, check_windows, run


def frozen_roots(workspace, native):
    verify_panel(workspace)
    paths = [game_path(workspace, policy, seed) for policy in POLICIES for seed in SEEDS]
    raw = run([native, *paths])
    rows = {}
    excluded = []
    plies = []
    for line in raw.splitlines():
        replay = REPLAY.fullmatch(line)
        if replay:
            plies.append(int(replay[1]))
        elif line.startswith("NONFLAG "):
            _, seed, ply = line.split()
            excluded.append((int(seed), int(ply)))
        elif line.startswith("ROOTS "):
            _, policy, seed, *counts = line.split()
            key = policy, int(seed)
            if key in rows:
                raise ValueError("duplicate frozen game")
            rows[key] = tuple(map(int, counts))
        else:
            raise ValueError("unexpected native output")
    if list(rows) != [(policy, seed) for policy in POLICIES for seed in SEEDS]:
        raise ValueError("frozen root panel incomplete or misordered")
    if len(plies) != 120 or tuple(map(sum, (plies[:60], plies[60:]))) != tuple(POLICIES.values()):
        raise ValueError("frozen panel plies changed")
    old, new = POLICIES
    old_rows = [rows[old, seed] for seed in SEEDS]
    new_rows = [rows[new, seed] for seed in SEEDS]
    if (sum(row[0] for row in old_rows), sum(row[1] for row in old_rows)) != (295, 1):
        raise ValueError("old flag-route choices drifted")
    roots, selected, flag_roots, flag_selected, claims, _ = map(sum, zip(*new_rows))
    if roots != 181 or flag_selected != flag_roots or claims == 0:
        raise ValueError(f"W1 gate failed {flag_selected}/{flag_roots}; total selected={selected}/{roots}")
    print(json.dumps(dict(frozen_games=120, old_w1_selected=[1, 295], certified_w1=[flag_selected, flag_roots],
                          all_w1=[selected, roots], claims=claims, false_claims=0,
                          nonflag_roots=excluded)), flush=True)
    return {seed: rows[new, seed][-1] for seed in SEEDS if rows[new, seed][0]}


def classify_result(result, team):
    if result in (3, 4):
        return "draw" if result == 3 else "truncated"
    return "win" if result == team + 1 else "loss"


def follow_up(workspace, engine, diagnostic, cohort):
    paths = []
    for seed in SEEDS:
        path = workspace / f"{seed}.jsonl"
        run([engine, "simulate", str(seed), path, ROOT/"config/ruleset-selfplay.json",
             ROOT/"config/observation.json", "flag-route-certified"])
        paths.append(path)
    lines = iter(run([diagnostic, *paths]).splitlines())
    overall, fixed_w1, observed_w1 = Counter(), Counter(), Counter()
    quiet = Counter()
    for seed in SEEDS:
        replay = REPLAY.fullmatch(next(lines, ""))
        row = json.loads(next(lines))
        if not replay or (row["plies"], row["result"]) != tuple(map(int, replay.groups())):
            raise ValueError("follow-up trajectories failed native replay verification")
        check_windows(row)
        result = row["result"]
        overall[{1: "team0_win", 2: "team1_win", 3: "draw", 4: "truncated"}[result]] += 1
        quiet["overall"] += row["no_progress_draw"]
        if seed in cohort:
            fixed_w1[classify_result(result, cohort[seed])] += 1
            quiet["fixed_w1"] += row["no_progress_draw"]
        observed = row["windows"]["W1"]["result"]
        if observed != "no_hit":
            observed_w1[{"natural_draw": "draw", "counter_loss": "loss"}.get(observed, observed)] += 1
            quiet["observed_w1"] += row["no_progress_draw"]
    if next(lines, None) is not None:
        raise ValueError("unexpected extra follow-up rows")
    print(json.dumps(dict(same_seeds=60, overall=overall, fixed_w1=fixed_w1,
                          observed_w1=observed_w1, quiet_draws=quiet)), flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT/"build/c5b")
    parser.add_argument("--bin", type=Path, default=ROOT/"build")
    parser.add_argument("--follow-up", type=Path)
    args = parser.parse_args()
    start = perf_counter()
    cohort = frozen_roots(args.workspace, args.bin/"p0_3b_certified_win.exe")
    print(f"frozen_root_seconds={perf_counter()-start:.3f}", flush=True)
    if args.follow_up:
        args.follow_up.mkdir(parents=True)
        start = perf_counter()
        follow_up(args.follow_up, args.bin/"junqi.exe", args.bin/"p0_3_conversion.exe", cohort)
        print(f"follow_up_seconds={perf_counter()-start:.3f}", flush=True)


if __name__ == "__main__":
    main()

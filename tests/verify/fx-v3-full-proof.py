"""Recompute FX acceptance from the registered, local raw evidence."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

TESTS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TESTS / "fx"), str(TESTS / "vf")]
from estimate import interval, ratio
import run as fx


def games(cfg, stage):
    data = fx.rows(fx.WORK / f"{stage}.jsonl")
    hashes = fx.fingerprints(cfg)
    for key in ("seed", "layout"):
        if len({g[key] for g in data}) != len(data):
            raise ValueError(f"duplicate {key} in {stage}")
    for game in data:
        if game["schema"] != "FX0001" or game["stage"] != stage or game["fingerprints"] != hashes:
            raise ValueError(f"mismatched evidence inputs for {stage}")
        roots = game["roots"]
        plies = [r["ply"] for r in roots]
        if plies != sorted(set(plies)) or any(not 0 <= r["actor"] < 4 for r in roots):
            raise ValueError(f"invalid root sequence in {stage}")
        if stage in ("pilot", "divergence", "smoke") and plies != list(range(game["end"][1])):
            raise ValueError(f"missing trajectory roots in {stage}")
        for root in roots:
            probes = [root["proof"]]
            if stage == "pilot":
                probes.append(root["other"])
            for p in probes:
                if (not 0 < p["nodes"] <= cfg["nodes"] or p["ns"] < 0 or
                        (p["fired"] and p["exhausted"]) or
                        (not p["fired"] and p["new"] != root["old"])):
                    raise ValueError(f"invalid proof telemetry in {stage}")
    return data


def ladder(cfg, data, confirmations):
    want = {seed: (targets, layout) for seed, targets, layout in fx.ladder_requests(cfg)}
    for game in data:
        targets, layout = want[game["seed"]]
        if game["layout"] != layout or len(game["roots"]) != len(targets):
            raise ValueError("FX frozen ladder target metadata mismatch")
        for root, expected in zip(game["roots"], targets):
            if any(root[field] != expected[field] for field in ("ply", "actor", "tier", "old")) or (
                    root["before"] != expected["correct"] or root["after"] not in (-1, 0, 1)):
                raise ValueError("FX frozen ladder identity or grade mismatch")
    confirmed = {}
    eligible = {seed: (targets, layout) for seed, targets, layout in fx.confirmation_requests(cfg)}
    for game in confirmations:
        targets, layout = eligible[game["seed"]]
        if game["layout"] != layout or len(game["roots"]) != len(targets):
            raise ValueError("FX ladder confirmation identity mismatch")
        for root, expected in zip(game["roots"], targets):
            if any(root[field] != expected[field] for field in ("ply", "actor", "tier", "old")) or (
                    root["before"] != 1 or root["after"] != 1 or fx.changed(root)):
                raise ValueError("FX ladder confirmation did not prove the same move in both arms")
            confirmed[game["seed"], root["ply"]] = root["tier"]
    grades = {}
    for tier in (1, 2):
        subset = [r for g in data for r in g["roots"] if r["tier"] == tier]
        grades[tier] = dict(count=len(subset), before=sum(r["before"] == 1 for r in subset),
                            after=sum(r["after"] == 1 for r in subset),
                            confirmed=sum(t == tier for t in confirmed.values()),
                            transitions=dict(Counter(f'{r["before"]}->{r["after"]}' for r in subset)))
    return grades


BOUNDS = {"win": (1, 1), "draw": (.5, .5), "loss": (0, 0), "truncated": (0, 1)}


def outcome(end, actor):
    result, plies, reason = end
    if not plies > 0 or not 0 < reason < 6 or result not in (1, 2, 3, 4):
        raise ValueError("FX effect leg is missing terminal metadata")
    if result in (1, 2):
        return "win" if result == 1 + actor % 2 else "loss"
    return "draw" if result == 3 else "truncated"


def estimate(cfg, grouped):
    values = []
    table = Counter()
    before_counts, after_counts = (Counter(dict.fromkeys(BOUNDS, 0)) for _ in range(2))
    for pairs in grouped:
        lo, hi = 0, 0
        for old, new, shared in pairs:
            table[f"{old}->{new}"] += 1
            before_counts[old] += 1
            after_counts[new] += 1
            if shared:
                continue
            before, after = BOUNDS[old], BOUNDS[new]
            lo += after[0] - before[1]
            hi += after[1] - before[0]
        if pairs:
            values.append((lo, hi, len(pairs)))
    if not values:
        return dict(pairs=0, layouts=0, decisive=False)
    lower, upper = ratio(values)
    lo, hi = interval(values, cfg["bootstrap_draws"], cfg["bootstrap_seed"])
    eq = cfg["equivalence_pp"]
    return dict(pairs=sum(r[2] for r in values), layouts=len(values), estimate=(lower+upper)/2,
                identified=[lower, upper], interval=[lo, hi], transitions=dict(table),
                before=dict(before_counts), after=dict(after_counts),
                decisive=lo > 0 or hi < 0 or -eq <= lo <= hi <= eq)


def effect(cfg, data):
    v3, heuristic, count, available = [], [], 0, 0
    for game in data:
        native_legs, heuristic_legs = [], []
        for r in game["roots"]:
            if not fx.changed(r):
                continue
            available += 1
            if len(r["heuristic"]) != cfg["heuristic_repeats"]:
                raise ValueError("FX repeated continuation count differs")
            if count >= cfg["minimum_points"]:
                continue
            native_legs.append((outcome(game["end"], r["actor"]), outcome(r["v3_after"], r["actor"]), False))
            heuristic_legs.extend((outcome(old, r["actor"]), outcome(new, r["actor"]), False)
                                  for old, new in r["heuristic"])
            count += 1
        v3.append(native_legs)
        heuristic.append(heuristic_legs)
    return dict(points=count, available=available, native=estimate(cfg, v3), heuristic=estimate(cfg, heuristic))


def whole(cfg, data):
    grouped, changed = [], 0
    for game in data:
        per_seat = {r["actor"]: r["whole_after"] for r in game["roots"] if fx.changed(r)}
        if len(per_seat) != len(game["roots"]):
            raise ValueError("FX whole block needs at most one first divergence per focal seat")
        changed += len(per_seat)
        grouped.append([(outcome(game["end"], seat), outcome(per_seat.get(seat, game["end"]), seat),
                         seat not in per_seat)
                        for seat in range(4)])
    return dict(estimate(cfg, grouped), blocks=len(data), changed_pairs=changed)


def integration(cfg, smoke):
    golden = (fx.ROOT / "tests/golden_seed42.sha256").read_text().strip()
    checks = {}
    for mode in ("full", "fast"):
        path = fx.WORK / f"check-{mode}.log"
        log = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
        checks[mode] = "CHECK PASS elapsed_seconds=" in log
        if mode == "full":
            checks[mode] &= (f"golden_seed42_sha256={golden}" in log and
                             "PASS C1 decision audits byte-identical" in log)
    dark = fx.rows(fx.WORK / "cli-dark.jsonl")
    dark_seeds = list(range(cfg["dark_first_seed"], cfg["dark_first_seed"] + cfg["dark_games"]))
    checks["dark"] = [r["seed"] for r in dark] == dark_seeds and all(
        r["plies"] > 0 and r["before_sha256"] == r["after_sha256"] and
        all(fx.digest(fx.WORK / "cli" / f'dark-{r["seed"]}-{tag}.jsonl') == r["before_sha256"]
            for tag in ("base", "candidate")) for r in dark)
    cli = fx.rows(fx.WORK / "cli-smoke.jsonl")
    checks["smoke"] = len(cli) == len(smoke) == 1 and cli[0]["seed"] == smoke[0]["seed"] and (
        cli[0]["actors"] == [0, 1, 2, 3] and cli[0]["changed"] > 0 and
        cli[0]["after_elimination"] > 0 and cli[0]["collisions"] > 0 and
        fx.digest(fx.WORK / "cli" / f'full-{cli[0]["seed"]}.jsonl') == cli[0]["sha256"])
    for r in dark + cli:
        for path, expected in r["fingerprints"].items():
            # Both CLI stages ran before the integration build could replace junqi.exe.
            measured = fx.ENGINE if path == "build/junqi.exe" else fx.ROOT / path
            if fx.digest(measured) != expected:
                raise ValueError("FX CLI artifact changed")
    control = fx.rows(fx.WORK / "controls.jsonl")
    checks["cache"] = len(control) == 1 and "PASS tactical depth=3/2" in control[0]["output"]
    checks["practice"] = subprocess.run(
        ["git", "diff", "--quiet", "7c4f8fb", "--", "start-mvp.ps1", "Start-MVP.cmd", "config/dp-practice.json"],
        cwd=fx.ROOT).returncode == 0
    return checks


def lint():
    report = fx.ROOT / "docs/REPORTS/fx-v3-full-proof.md"
    commands = [
        ["tools/check_scope.py", "--ticket", "fx-v3-full-proof"],
        ["tools/agent_lint.py", "--receipt", report],
        *[["tools/agent_lint.py", "--log", fx.WORK / f"check-{mode}.log"] for mode in ("full", "fast")],
    ]
    return [subprocess.run([sys.executable, *args], cwd=fx.ROOT, capture_output=True).returncode == 0
            for args in commands]


def collect():
    cfg = fx.config()
    pilot, grades, confirmed, points, blocks, smoke = (games(cfg, stage) for stage in
        ("pilot", "ladder", "ladder-confirm", "divergence", "whole", "smoke"))
    report = dict(pilot={}, ladder=ladder(cfg, grades, confirmed),
                  divergence=effect(cfg, points), whole=whole(cfg, blocks))
    holds = fx.rows(fx.WORK / "blocks.jsonl")
    totals = {stage: sum(r["seconds"] for r in holds if r["stage"] == stage)
              for stage in ("pilot", "divergence", "whole", "ladder")}
    if pilot:
        report["pilot"] = {name: fx.timing(pilot, field) for name, field in (("off", "proof"), ("on", "other"))}
        workloads = [sum(r[field]["ns"] for g in pilot for r in g["roots"]) for field in ("proof", "other")]
        for (name, stats), work in zip(report["pilot"].items(), workloads):
            seconds = totals["pilot"] * work / sum(workloads)
            stats.update(firing_rate=stats["fired"]/stats["roots"],
                         projected_points_per_minute=stats["changed"]*60/seconds if seconds else 0)
    registered = (("pilot", pilot), ("divergence", points), ("whole", blocks))
    gates = integration(cfg, smoke)
    gates["scope_and_lint"] = all(lint())
    gates["sequence"] = all([g["seed"] for g in data] ==
                            list(range(cfg[f"{name}_first_seed"], cfg[f"{name}_first_seed"]+len(data)))
                            for name, data in registered)
    gates["pilot"] = (len(pilot) == cfg["pilot_games"] and 0 < totals["pilot"] <= cfg["pilot_seconds"] and
                      report["pilot"]["off"]["projected_points_per_minute"] >=
                      60 * cfg["minimum_points"] / cfg["divergence_seconds"])
    gates["forcing"] = bool(smoke) and all(not g["forcing_first"] for g in
                                          pilot + grades + confirmed + points + blocks + smoke)
    gates["ladder"] = all(r["after"] + r["confirmed"] == r["count"] == cfg["ladder_per_tier"] and r["before"] == 34
                          for r in report["ladder"].values())
    d, w = report["divergence"], report["whole"]
    gates["divergence"] = (d["points"] >= cfg["minimum_points"] and d["native"]["decisive"] and
                           d["heuristic"]["decisive"] and 0 < totals["divergence"] <= cfg["divergence_seconds"])
    gates["whole"] = w["blocks"] >= cfg["whole_blocks"] and w["decisive"]
    unique = [g["layout"] for g in pilot + grades + points + blocks]
    gates["independent_layouts"] = len(unique) == len(set(unique))
    report.update(gates=gates, seconds=totals)
    return report


if __name__ == "__main__":
    try:
        result = collect()
        print(json.dumps(result, indent=2))
        sys.exit(0 if all(result["gates"].values()) else 1)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"FX evidence failure: {error}")

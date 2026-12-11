"""Project six-lane continuation throughput without treating reused layouts as new."""

from collections import defaultdict
import json
from math import sqrt
from pathlib import Path
from statistics import mean, stdev, variance

import rt2_followup as follow
from rt2_design import read
from rt2_screening import WORK
from c2_paired_evidence import labels
from t0_power import half_width

FIELDS = ("seed", "focal", "ply", "repeat", "arm")
CELLS = (("fresh", "v3"), ("recorded", "v3"),
         ("fresh", "t1"), ("recorded", "t1"),
         ("fresh", "heuristic-3-all"), ("recorded", "heuristic-3-all"))


def paired_points(rows):
    by_point = defaultdict(list)
    for key in sorted(rows):
        if key[-1] != "old":
            continue
        new = rows[*key[:-1], "new"]
        old = rows[key]
        if (new["opening"], new["first"]) != (old["opening"], old["first"]):
            raise ValueError("paired continuation opening drift")
        _, lo_old, hi_old = labels(old)
        _, lo_new, hi_new = labels(new)
        by_point[key[:3]].append((lo_new-hi_old, hi_new-lo_old))
    if any(len(values) != follow.REPEATS for values in by_point.values()):
        raise ValueError("partial screening repeat grid")
    return by_point


def point_statistics(groups):
    by_layout = defaultdict(list)
    for key, repeats in groups.items():
        by_layout[key[0]].append(tuple(map(mean, zip(*repeats, strict=True))))
    by_layout = [by_layout[seed] for seed in follow.probe.PROBE_SEEDS]
    points = list(zip(*(pair for group in by_layout for pair in group), strict=True))
    bounds = list(map(mean, points))
    n = len(groups)
    blocks = len(by_layout)
    # Block residuals yield a ratio estimate with the observed number of roots per block.
    clustered_sd = max(stdev((sum(row[end] for row in group) - bounds[end] * len(group)) * blocks / n
                             for group in by_layout) for end in range(2))
    mc_sd = max(sqrt(sum(variance(row[end] for row in group)
                         for group in groups.values())) / n for end in range(2))
    return dict(points=n, blocks=blocks, sd_per_point=max(map(stdev, points)),
                bounds=bounds, ratio_block_sd=clustered_sd, conditional_mc_sd=mc_sd)


def projections(stats, wall, sampling, changed_per_game):
    unknown = (stats["bounds"][1] - stats["bounds"][0]) / 2
    per_point = wall / stats["points"]
    numbers = {}
    for minutes in (15, 45, 60):
        capacity = int(minutes * 60 / per_point)
        layouts = capacity * stats["blocks"] // stats["points"]
        if sampling == "recorded":
            layouts = min(layouts, stats["blocks"])
        estimate = half_width(layouts, stats["ratio_block_sd"]) + unknown if layouts >= 2 else None
        entry = dict(continuation_point_capacity=capacity, independent_layouts=layouts,
                     half_width_per_move=estimate,
                     half_width_per_game=estimate * changed_per_game if estimate is not None else None)
        if sampling == "recorded" and capacity >= stats["points"]:
            # This conditional Monte Carlo estimate ignores layout selection uncertainty.
            k = max(follow.REPEATS, capacity * follow.REPEATS // stats["points"])
            entry.update(conditional_repeats=k,
                         conditional_half_width_per_move=1.96*stats["conditional_mc_sd"]/sqrt(k) + unknown)
        numbers[minutes] = entry
    return numbers


def historical_reference():
    path = Path("D:/junqi-lab/build/rt/halving/v3-dark.jsonl")
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    points = sum(root["old"] != root["new"] for row in rows for root in row["rt"])
    if len(rows) != 632 or points != 665:
        raise ValueError("historical CCW throughput reference differs")
    return dict(direction="ccw", games=len(rows), points=points, lanes=6, hours=1.353,
                wall_seconds_per_point=1.353*3600/points, sha256=follow.rt.digest(path))


def variant(sampling, lineup, shadow_seconds, changed_per_game):
    if (sampling, lineup) == ("fresh", "v3"):
        source = WORK.parent
        path = source / "branch.jsonl"
        fingerprint = follow.rt.digest(source / "inputs.json")
        seconds = read(source / "branch-run.json")["seconds"]
    else:
        source = WORK / f"{sampling}-{lineup}"
        path = source / "branch.jsonl"
        measured = read(source / "run.json")
        fingerprint, seconds = measured["fingerprint"], measured["seconds"]
        if (fingerprint != follow.rt.digest(WORK / "inputs.json") or measured["sha256"] != follow.rt.digest(path)):
            raise ValueError("screening variant hash mismatch")
    groups = paired_points(follow.indexed(path, FIELDS, fingerprint))
    stats = point_statistics(groups)
    wall = seconds + (shadow_seconds if sampling == "fresh" else 0)
    return dict(stats, lineup=lineup, sampling=sampling, runs=len(groups)*follow.REPEATS*2,
                branch_seconds=seconds, wall_seconds=wall, lanes=6, wall_seconds_per_point=wall / len(groups),
                projections=projections(stats, wall, sampling, changed_per_game))


def screening():
    folder = WORK.parent
    manifest = read(WORK / "inputs.json")
    if (manifest["shadow"] != follow.rt.digest(folder / "shadow.jsonl") or
            manifest["native"] != follow.rt.digest(WORK / "continuation_native.cpp") or
            manifest["native_exe"] != follow.rt.digest(WORK / "continuation_native.exe")):
        raise ValueError("screening manifest references different assets")
    fingerprint = follow.rt.digest(folder / "inputs.json")
    shadow = follow.indexed(folder / "shadow.jsonl", ("seed", "focal"), fingerprint)
    changed_per_game = len(follow.changed(shadow)) / len(shadow)
    seconds = read(folder / "shadow-run.json")["seconds"]
    variants = [variant(sampling, lineup, seconds, changed_per_game) for sampling, lineup in CELLS]
    return dict(changed_per_game=changed_per_game, projected_budgets=[15, 45, 60],
                variants=variants, historical_throughput=historical_reference(),
                screening_seconds=sum(row["branch_seconds"] for row in variants if
                                      (row["sampling"], row["lineup"]) != ("fresh", "v3")))

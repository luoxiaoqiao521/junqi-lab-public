"""Recompute RT2 follow-up diagnostics and clustered power estimates."""

from collections import Counter
from math import ceil, sqrt
from random import Random
from statistics import mean, stdev

import clockwise_probe as probe
import rt2_followup as follow
from rt2_design import PILOT_BUDGET_HOURS, read
from c2_paired_evidence import labels
from serial_public_value_calibration import paired_interval
from t0_power import half_width, minimum_blocks, power

rt = probe.rt


def empty_round(root):
    for sampled, _, attempts, rejected, unresolved, missed, _ in root["screening"]:
        if not sampled:
            return "screen", attempts, rejected, unresolved, missed
    return "confirm", *(root[key] for key in ("attempts", "rejected", "unresolved", "failed_fill"))


def by_phase(roots, multiplier):
    phase = [Counter(roots=0, empty=0, screen=0, confirm=0, exhausted=0, attempts=0, rejected=0,
                     unresolved=0, failed_fill=0, rejection_only=0, unresolved_only=0, mixed=0,
                     fill_only=0) for _ in range(4)]
    for root in roots:
        counter = phase[root["ply"] // 20]
        counter["roots"] += 1
        if not root["empty"]:
            continue
        stage, attempts, rejected, unresolved, missed = empty_round(root)
        limit = multiplier * (2 if stage == "screen" else 8)
        if attempts != limit or attempts != rejected + unresolved + missed:
            raise ValueError("empty round does not account for its full attempt budget")
        counter.update(dict(empty=1, exhausted=1, attempts=attempts, rejected=rejected,
                            unresolved=unresolved, failed_fill=missed))
        counter[stage] += 1
        reason = "mixed"
        for label, count in (("rejection_only", rejected), ("unresolved_only", unresolved), ("fill_only", missed)):
            if count == attempts:
                reason = label
        counter[reason] += 1
    return [dict(plies=[20*i, 20*i+19], **counts) for i, counts in enumerate(phase)]


def fallback(fingerprint):
    old = rt.records(probe.WORK / "probe-prefix.jsonl")
    double = follow.indexed(follow.WORK / "double.jsonl", ("seed", "focal"), fingerprint)
    if len(old) != 24 or set(double) != {(s, f) for s, f, _ in old}:
        raise ValueError("incomplete matched doubling diagnostic")
    roots = []
    for (seed, focal, _), row in sorted(old.items()):
        new = double[seed, focal]
        if row["events_sha256"] != new["events_sha256"]:
            raise ValueError("doubling changed a T1/v3 reference trajectory")
        for a, b in zip(row["rt"], new["rt"], strict=True):
            if (a["ply"], a["actor"], a["old"]) != (b["ply"], b["actor"], b["old"]):
                raise ValueError("doubling did not replay the same root")
            roots.append((a, b))
    transitions = Counter(f"{a['empty']}->{b['empty']}" for a, b in roots)
    return dict(roots=len(roots), attempts_32=by_phase((a for a, _ in roots), 32),
                attempts_64=by_phase((b for _, b in roots), 64), transitions=dict(transitions))


def root_effects(fingerprint):
    shadow = follow.indexed(follow.WORK / "shadow.jsonl", ("seed", "focal"), fingerprint)
    branches = follow.indexed(follow.WORK / "branch.jsonl", ("seed", "focal", "ply", "repeat", "arm"), fingerprint)
    expected = follow.changed(shadow)
    if len(shadow) != 24 or len(branches) != len(expected) * follow.REPEATS * 2:
        raise ValueError("incomplete continuation grid")
    by_layout = {seed: [] for seed in probe.PROBE_SEEDS}
    unique = {}
    for key in sorted(expected):
        bounds, trajectories = [], set()
        for repeat in range(follow.REPEATS):
            old, new = [branches[*key, repeat, arm] for arm in ("old", "new")]
            parent = shadow[key[:2]]
            if any((row["opening"], row["first"]) != (parent["opening"], parent["first"]) for row in (old, new)):
                raise ValueError("continuation branch comes from a different layout or first seat")
            _, old_low, old_high = labels(old)
            _, new_low, new_high = labels(new)
            bounds.append((new_low-old_high, new_high-old_low))
            trajectories.add((old["continuation_sha256"], new["continuation_sha256"]))
        by_layout[key[0]].append(tuple(map(mean, zip(*bounds, strict=True))))
        unique[key] = len(trajectories)
    counts = Counter(labels(row)[0] for row in branches.values())
    timing = {mode: read(follow.WORK / f"{mode}-run.json") for mode in ("shadow", "branch")}
    if any(row["evidence_sha256"] != fingerprint for row in timing.values()):
        raise ValueError("continuation timing provenance differs")
    return by_layout, counts, Counter(unique.values()), sum(row["seconds"] for row in timing.values())


def ratio_interval(layouts):
    totals = [(sum(low for low, _ in block), sum(high for _, high in block), len(block))
              for block in layouts]
    rng = Random(787003)
    lows, highs = [], []
    for _ in range(6000):
        sample = rng.choices(totals, k=len(totals))
        low, high, count = map(sum, zip(*sample, strict=True))
        if count:
            lows.append(low / count)
            highs.append(high / count)
    if len(lows) < 5900:
        raise ValueError("too few block resamples with divergence points")
    return [sorted(lows)[len(lows)//40], sorted(highs)[len(highs)-1-len(highs)//40]]


def continuation_power(blocks, seconds):
    lows, highs = zip(*blocks, strict=True)
    sd = max(stdev(lows), stdev(highs))
    bounds = [mean(lows), mean(highs)]
    unknown = (bounds[1] - bounds[0]) / 2
    per_block = seconds / len(blocks)
    n = int(3600 * PILOT_BUDGET_HOURS / per_block)
    result = dict(point_estimate=mean(bounds), finite_bounds=bounds, half_unknown_width=unknown,
                  bootstrap95=[paired_interval(lows)[0], paired_interval(highs)[1]], block_sd=sd,
                  budget_blocks=n, budget_hours=PILOT_BUDGET_HOURS, seconds_per_block=per_block)
    if sd > 0 and n >= 2:
        benefit, margin = .04 - unknown, .02 - unknown
        gain = minimum_blocks(sd, effect=benefit) if benefit > 0 else None
        equivalent = minimum_blocks(sd, width=margin) if margin > 0 else None
        result.update(budget_half_width=half_width(n, sd) + unknown,
                      budget_power_at_delta=power(n, benefit * sqrt(n) / sd) if benefit > 0 else None,
                      gain_blocks=gain, gain_hours=gain * per_block / 3600 if gain else None,
                      centered_equivalence_blocks=equivalent,
                      centered_equivalence_hours=equivalent * per_block / 3600 if equivalent else None)
    return result


def method_b(fingerprint):
    by_layout, counts, unique, seconds = root_effects(fingerprint)
    groups = list(by_layout.values())
    blocks = [(sum(lo for lo, _ in group)/4, sum(hi for _, hi in group)/4) for group in groups]
    points = sum(map(len, groups))
    per_game = continuation_power(blocks, seconds)
    for key in ("budget", "gain", "centered_equivalence"):
        n = per_game.get(f"{key}_blocks")
        if n is not None:
            per_game[f"{key}_shadow_games"] = 4 * n
            per_game[f"{key}_continuation_games"] = ceil(n * sum(counts.values()) / len(groups))
    root_low = sum(low for group in groups for low, _ in group) / points
    root_high = sum(high for group in groups for _, high in group) / points
    return dict(layouts=len(groups), shadow_games=4*len(groups), points=points,
                repeats=follow.REPEATS, continuation_games=sum(counts.values()),
                changed_moves_per_game=points/(4*len(groups)), per_move_estimate=mean((root_low, root_high)),
                per_move_bounds=[root_low, root_high], per_move_bootstrap95=ratio_interval(groups),
                continuation_outcomes=dict(counts), distinct_pairs_per_root=dict(unique),
                seconds=seconds, per_game=per_game)

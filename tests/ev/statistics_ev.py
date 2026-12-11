"""Layout-clustered paired scores and four-look stopping rules."""
from collections import Counter
from math import sqrt
from statistics import NormalDist, mean, stdev
import sys

from build import ROOT

sys.path.insert(0, str(ROOT / "tests/vf"))
from estimate import outcome, scores

NORMAL = NormalDist()
LOOKS = (.25, .5, .75, 1.0)


def pair(old, new, actor, shared=False):
    ends = [dict(result=e[0], plies=e[1], end_reason=e[2]) for e in (old, new)]
    transition = "->".join(outcome(e, actor) for e in ends)
    if shared:
        return (0, 0), transition
    (a, b), (c, d) = [scores(e, actor) for e in ends]
    return (100 * (c - b), 100 * (d - a)), transition


def boundary_constant(alpha):
    # O'Brien–Fleming shape, calibrated conservatively by the union bound.
    low, high = 0.0, 10.0
    for _ in range(55):
        c = (low + high) / 2
        total = sum(2 * NORMAL.cdf(-c / sqrt(t)) for t in LOOKS)
        if total > alpha:
            low = c
        else:
            high = c
    return high


def selected(root, subset):
    if subset == "all":
        return True
    if subset == "first_response":
        return bool(root["first_response"])
    if subset == "senior":
        return root["rank"] >= 10
    if subset == "ib_guard":
        return bool(root["guard"])
    if subset == "ib_h2":
        return bool(root["p18"] and root["old"] != root["next"])
    if subset == "ib_h3":
        return bool(root["guard"] and root["rank"] >= 10)
    raise ValueError(f"unknown subset {subset}")


def layout_values(row, mode, subset, team, native, repeats):
    if mode == "whole":
        return [[pair(r["off"], r["on"], team, not r.get("panel", r)["changed"])]
                for r in row["rotations"]]
    groups = []
    for root in row["roots"]:
        if not selected(root, subset):
            continue
        same = root["old"] == root["next"]
        if same:
            groups.append([((0, 0), "same_move->same_move")] * (1 if native else repeats))
            continue
        legs = [(row["end"], root["native"])] if native else root["heuristic"]
        groups.append([pair(a, b, root["actor"]) for a, b in legs])
    return groups


def decision(lo, hi, delta):
    if lo > 0:
        return "positive"
    if hi < 0:
        return "negative"
    if lo >= -delta / 2 and hi <= delta / 2:
        return "equivalent"
    return "inconclusive"


def estimate(rows, hypothesis, z, team=0, native=False, repeats=1, formal_layouts=None):
    mode, subset = hypothesis["mode"], hypothesis["subset"]
    clusters, transitions, repeat_variances = [], Counter(), []
    points = supporting = 0
    for row in rows:
        groups = layout_values(row, mode, subset, team, native, repeats)
        data = [bounds for group in groups for bounds, transition in group]
        transitions.update(transition for group in groups for bounds, transition in group)
        clusters.append((sum(a for a, _ in data), sum(b for _, b in data), len(data)))
        points += len(groups)
        supporting += bool(groups)
        for group in groups:
            if len(group) > 1:
                repeat_variances.append(stdev((a + b) / 2 for (a, b), _ in group) ** 2)
    count = sum(n for _, _, n in clusters)
    result = dict(layouts=len(rows), supporting_layouts=supporting, points=points, pairs=count,
                  estimate_pp=None, identified_pp=None, ci_pp=None, halfwidth_pp=None,
                  predicted_halfwidth_pp=None, pair_noise_pp=None, layout_noise_pp=None,
                  transitions=dict(sorted(transitions.items())), status="insufficient")
    if count == 0 or len(clusters) < 2 or supporting < 2:
        return result
    lo, hi = (sum(row[i] for row in clusters) / count for i in (0, 1))
    n = len(clusters)
    low_se = stdev(a - size * lo for a, _, size in clusters) * sqrt(n) / count
    high_se = stdev(b - size * hi for _, b, size in clusters) * sqrt(n) / count
    cluster_noise = sqrt(n) * (low_se + high_se) / 2
    lower, upper = lo - z * low_se, hi + z * high_se
    prediction = ((hi - lo) / 2 + z * cluster_noise / sqrt(formal_layouts)
                  if formal_layouts else None)
    return dict(result, estimate_pp=(lo + hi) / 2, identified_pp=[lo, hi], ci_pp=[lower, upper],
                halfwidth_pp=(upper - lower) / 2, predicted_halfwidth_pp=prediction,
                pair_noise_pp=sqrt(mean(repeat_variances)) if repeat_variances else None,
                layout_noise_pp=cluster_noise, status=decision(lower, upper, hypothesis["delta_pp"]))

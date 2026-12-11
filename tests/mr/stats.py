"""Recompute MR assessment, power projection and layout-cluster intervals."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import ceil, sqrt
from statistics import mean, variance


LABELS = ("good", "slack", "questionable", "losing")
KINDS = ("flag", "capture", "defense", "quiet")
REPLIES = {-1: "none", 0: "root", 1: "enemy_next", 2: "partner", 3: "enemy_previous"}
CHECKS = ("one_move_win", "post_move_loss_risk", "forced_win")
UNKNOWN = 3


def pairs(played, other):
    return [50 * (right[0] - left[0]) for left, right in zip(played, other, strict=True)
            if left[0] != UNKNOWN and right[0] != UNKNOWN]


def best(screen):
    def gain(other):
        delta = pairs(screen[0], other)
        return Fraction(sum(delta), len(delta)) if delta else Fraction(-101)

    return max(range(len(screen)), key=lambda i: gain(screen[i]) if i else 0)


def grade(loss):
    return LABELS[sum(loss > cut for cut in (1, 5, 15))]


def validate_trials(trials, k):
    if len(trials) != k or any(len(row) != 2 or row[0] not in range(4) or row[1] not in REPLIES
                               for row in trials):
        raise ValueError("malformed continuation evidence")


def assessed(row, name, index, k):
    evidence = row["lineups"][index]
    screen = evidence["screen"]
    if len(screen) != len(row["moves"]) or not 1 <= len(screen) <= 5:
        raise ValueError("inconsistent candidate count")
    if (len({tuple(move) for move in row["moves"]}) != len(screen)
            or any(len(move) != 2 or not all(0 <= node < 129 for node in move) for move in row["moves"])):
        raise ValueError("bad move identity")
    played, alternate = evidence["played"], evidence["alternative"]
    for trials in (*screen, played, alternate):
        validate_trials(trials, k)
    elected = best(screen)
    if elected != evidence["best"] or (elected == 0 and played != alternate):
        raise ValueError("candidate selection does not match screen")
    delta = pairs(played, alternate)
    vote = Counter(reply for _, reply in played)
    reply = max(vote, key=lambda x: (vote[x], -abs(x + 1), -x))
    rank = row["rank"]
    if not (2 <= rank <= 11 and row["type"] in KINDS and row["seat"] in range(4)
            and row["threat"] in (0, 1) and row["contact"] in (0, 1) and row["retired"] in range(4)
            and len(row["checks"]) == 3
            and all(code in (-1, 0, 1) for code in row["checks"])):
        raise ValueError("out-of-range root tags")
    tags = {"type": row["type"], "phase": str(row["ply"] // 50 * 50),
            "rank": "bomb" if rank == 2 else "junior" if rank <= 6 else "middle" if rank <= 8 else "senior",
            "own_flag_threat": str(row["threat"]), "reply": REPLIES[reply],
            "retired": str(row["retired"]), "contact": str(row["contact"])}
    return dict(name=name, tags=tags, layout=row["layout"], checks=row["checks"],
                loss=mean(delta) if delta else None, variance=variance(delta) if len(delta) >= 2 else None,
                stable_pairs=len(delta), screen_trunc=[sum(score == UNKNOWN for score, _ in arm) for arm in screen],
                refit_trunc=[sum(score == UNKNOWN for score, _ in arm) for arm in (played, alternate)],
                bound=(sum(delta) / k, 100 * (k - len(delta)) / k))


def critical(df):
    if df <= 3:
        return (12.706, 4.303, 3.182)[df - 1]
    z = 1.96
    return z + (z**3 + z) / (4 * df) + (5*z**5 + 16*z**3 + 3*z) / (96 * df**2)


def metrics(group, burden):
    known = [row for row in group if row["loss"] is not None]
    mistakes = [row for row in known if row["loss"] > 1]
    avg = mean(row["loss"] for row in known) if known else None
    blocks = defaultdict(list)
    for row in known:
        blocks[row["layout"]].append(row["loss"])
    b = len(blocks)
    width = None
    if b >= 2:
        residuals = [b * (sum(values) - avg * len(values)) / len(known) for values in blocks.values()]
        width = critical(b-1) * sqrt(variance(residuals) / b)
    lower = mean(row["bound"][0] - row["bound"][1] for row in group)
    upper = mean(row["bound"][0] + row["bound"][1] for row in group)
    gross = sum(max(0, row["loss"]) for row in known)
    noise = [row["variance"]/row["stable_pairs"] for row in known if row["variance"] is not None]
    unknown_width = max(abs(lower-avg),abs(upper-avg)) if known else 100
    delta = 2 - unknown_width
    precision_gap = (max(0,ceil(len(group) * (width/delta)**2) - len(group))
                     if width is not None and delta > 0 else None)
    count_gap = max(0,ceil(len(group) * 100 / len(mistakes)) - len(group)) if mistakes else None
    return {"n": len(group), "known": len(known), "layouts": b, "mistakes": len(mistakes),
            "mistake_rate": len(mistakes) / len(known) if known else None,
            "loss": avg, "half_width": width, "trunc_bounds": [lower, upper],
            "repeat_noise": sqrt(mean(noise)) if noise else None,
            "approx_extra_type_roots": [precision_gap, count_gap],
            "burden": gross, "share": gross / burden if burden else None,
            "checks": {name: [sum(row["checks"][i] == outcome for row in mistakes) for outcome in (1, -1)]
                       for i, name in enumerate(CHECKS)}}


def summarize(roots, cfg, k):
    report = {}
    for index, name in enumerate(cfg["policies"]):
        judged = [assessed(row, name, index, k) for row in roots]
        known = [row for row in judged if row["loss"] is not None]
        burden = sum(max(0, row["loss"]) for row in known)
        groups = defaultdict(list)
        for row in judged:
            for axis, value in row["tags"].items():
                groups[axis, value].append(row)
        tags = {f"{axis}/{value}": metrics(group, burden) for (axis, value), group in sorted(groups.items())}
        types = sorted((tag for tag in tags if tag.startswith("type/")),
                       key=lambda tag: (-tags[tag]["burden"], tag))
        grades = Counter(grade(row["loss"]) for row in known)
        report[name] = {"grades": {grade: grades[grade] for grade in LABELS},
                        "unknown": len(judged) - len(known), "overall": metrics(judged, burden),
                        "tags": tags, "types": types,
                        "screen_truncated_by_candidate": [sum(row["screen_trunc"][i] for row in judged
                                                              if i < len(row["screen_trunc"]))
                                                         for i in range(5)],
                        "refit_truncated": [sum(row["refit_trunc"][i] for row in judged) for i in (0, 1)]}
    return report


def project(roots, cfg, seconds, panel_cap):
    pilot_k = cfg["pilot_k"]
    n = len(roots)
    report = summarize(roots, cfg, pilot_k)
    cells = []
    for index, policy in enumerate(cfg["policies"]):
        for tag in report[policy]["types"][:3]:
            row = report[policy]["tags"][tag]
            matched = [assessed(root, policy, index, pilot_k) for root in roots
                       if root["type"] == tag.split("/")[1]]
            variances = [root["variance"] for root in matched if root["variance"] is not None]
            noise = mean(variances) if variances else 10000.0
            width = row["half_width"] if row["half_width"] is not None else 100.0
            var = max(0.0, row["known"] * (width / 1.96)**2 - noise / pilot_k)
            cells.append((row["known"]/n, row["mistakes"]/n, var, noise))
    plans = []
    for k in range(cfg["scan_min_k"], cfg["k_max"]+1):
        # Reserve time for panel generation and validate the projection against actual lock time.
        capacity = min(panel_cap, int(0.85 * cfg["scan_seconds"] / (seconds/n) * pilot_k/k))
        required = [max(100 / errors if errors else float("inf"),
                        (1.96/2)**2 * (var + noise/k) / rate if rate else float("inf"))
                    for rate, errors, var, noise in cells]
        target = max(required, default=float("inf"))
        count = max(1, min(capacity, ceil(target) if target < float("inf") else capacity))
        power = min((min(count*errors/100, 2 / (1.96*sqrt((var+noise/k)/(count*rate))))
                     if rate and var+noise/k else count*errors/100 for rate, errors, var, noise in cells),
                    default=0)
        plans.append((power, count, -k, capacity, target))
    power, count, negative_k, capacity, target = max(plans)
    return dict(k=-negative_k, n=count, capacity=capacity, feasibility=power,
                predicted_required_n=ceil(target) if target < float("inf") else None,
                pilot_seconds_per_root=seconds/n)

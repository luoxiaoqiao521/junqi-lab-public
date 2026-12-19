"""DG1 daily aggregates from HV2/HV3/HV4 JSONL match ledgers. No file names or row data in output."""
import argparse
import json
import math
import statistics
import sys
from fractions import Fraction
from pathlib import Path

ANCHORS = ("hv1", "hv3", "hv3_reduced")


def read_ledger(path):
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def validate(row):
    if not isinstance(row, dict) or type(row.get("units")) is not int or row["units"] not in (0, 1, 2):
        raise ValueError("invalid match units")
    side = row.get("swap", row.get("team"))
    if any(k in row for k in ("pair", "swap", "team")):
        if (type(row.get("pair")) is not int or row["pair"] < 0 or type(side) is not int
                or side not in (0, 1) or row.get("team", side) != side):
            raise ValueError("invalid pair")
    if "result" in row:
        result = row["result"]
        if type(result) is not int or result not in (1, 2, 3, 4):
            raise ValueError("unfinished match")
        if (row["units"] == 1) != (result >= 3) or (
                side is not None and result < 3 and row["units"] != 2 * (result == side + 1)):
            raise ValueError("result and units disagree")
    return side


def summary(rows):
    n = len(rows)
    if n < 2:
        raise ValueError("need at least two games for an SE")
    pairs = {}
    for row in rows:
        side = validate(row)
        if side is not None:
            pair = pairs.setdefault(row["pair"], {})
            if side in pair:
                raise ValueError("duplicate game")
            pair[side] = row["units"]
    if pairs and (2 * len(pairs) != n or any(len(p) != 2 for p in pairs.values())):
        raise ValueError("incomplete pairs or mixed ledgers")
    scores = [r["units"] / 2 for r in rows]
    truncated = sum(r.get("result") == 4 for r in rows)
    draws = scores.count(.5) - truncated
    # The screen registry uses per-game SE. Also show SE across whole swapped deals.
    pair_scores = [sum(p.values()) / 4 for p in pairs.values()]
    return dict(games=n, w_d_l=[scores.count(1), draws, scores.count(0)], truncated=truncated,
                draw_rate=draws / n, score=statistics.mean(scores), se=math.sqrt(statistics.variance(scores) / n),
                deals=len(pairs) if pairs else None,
                pair_se=math.sqrt(statistics.variance(pair_scores) / len(pairs)) if len(pairs) > 1 else None)


def spread(registry):
    """HV4 screen.py method of moments, using binomial noise for score-only registry entries."""
    if not isinstance(registry, list) or len(registry) < 2:
        raise ValueError("need at least two historical screens")
    scores, noise = [], []
    for row in registry:
        if (not isinstance(row, dict) or type(row.get("games")) is not int or row["games"] <= 0
                or type(row.get("score")) not in (float, int) or not 0 <= row["score"] <= 1):
            raise ValueError("invalid registry entry")
        score = row["score"]
        scores.append(score)
        noise.append(score * (1 - score) / row["games"])
    return max(0., statistics.variance(scores) - statistics.mean(noise))


def shrunk(score, se, tau2):
    return .5 + (score - .5) * tau2 / (tau2 + se**2) if tau2 else .5


def status(trigger):
    if trigger is None:
        return "undetermined"
    return "triggered" if trigger else "clear"


def below(a, b):
    # Keep exact score boundaries (e.g. .55 minus .50) from tripping on roundoff.
    return a < b and not math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-14)


def elo(score):
    # Same finite endpoint convention as HV4 screen.py.
    s = min(max(score, 1e-4), 1 - 1e-4)
    return 400 * math.log10(s / (1 - s))


def drop(scores, predecessor, limit):
    if len(scores) < 2 or None in scores[-2:] or predecessor is None:
        return dict(status="undetermined")
    delta = scores[-2] - scores[-1]
    return dict(status=status(predecessor > .5 and below(limit, delta)), decline=delta,
                predecessor_score=predecessor)


def cusum(scores, args):
    if not scores or scores[-1] is None:
        return dict(status="undetermined")
    scores = [s for s in scores if s is not None]
    count = 3 if args.cusum_reference == "mean3" else 1
    if len(scores) < args.cusum_min or len(scores) <= count:
        return dict(status="undetermined")
    reference = statistics.mean(scores[:count])
    value = peak = 0.
    for n, score in enumerate(scores[count:], count + 1):
        value = max(0., value + reference - score - args.cusum_k)
        if n >= args.cusum_min:
            peak = max(peak, value)
    return dict(status=status(not below(peak, args.cusum_h)), reference=reference, value=value, peak=peak)


def slope(points, load, args):
    x, y = [], []
    for point in points:
        compute = point["compute"]
        if type(compute) not in (float, int) or not math.isfinite(compute) or compute <= 0:
            raise ValueError("invalid compute budget")
        x.append(math.log2(compute))
        y.append(elo(load(point["ledger"])["score"]))
    levels, last = 0, -math.inf
    for budget in sorted(x):
        if not below(budget - last, 1.):
            levels += 1
            last = budget
    if levels < args.slope_points:
        return dict(status="undetermined", doubling_points=levels)
    estimate = statistics.linear_regression(x, y).slope
    return dict(status=status(below(estimate, args.slope_min)), doubling_points=levels,
                elo_per_doubling=estimate)


def window(generation, load, args):
    end = generation["generation"]
    sample = generation.get("progress")
    if sample is None or end < args.progress_span:
        return dict(generation=end, status="undetermined")
    if type(sample["against"]) is not int or end - sample["against"] != args.progress_span:
        raise ValueError("wrong progress opponent")
    match = load(sample["ledger"])
    if match["games"] != args.progress_games:
        return dict(generation=end, status="undetermined", games=match["games"])
    # A null prediction explicitly marks a measurement made before the curve
    # existed. Never backfill an earlier decision with today's fitted slope.
    prediction = sample["prediction_elo"]
    if prediction is not None and (type(prediction) not in (int, float) or not math.isfinite(prediction)):
        raise ValueError("invalid progress prediction")
    threshold = args.floor_elo if prediction is None else prediction * args.prediction_fraction
    gain = elo(match["score"])
    return dict(generation=end, games=match["games"], gain_elo=gain, threshold=threshold,
                prediction_elo=prediction, status=status(below(gain, threshold)))


def progress(generations, load, args):
    recent = generations[-args.progress_streak:]
    windows = [window(g, load, args) for g in recent]
    complete = len(windows) == args.progress_streak and all(w["status"] != "undetermined" for w in windows)
    hit = all(w["status"] == "triggered" for w in windows) if complete else None
    return dict(status=status(hit), windows=windows)


def check_history(generations, curves):
    if not isinstance(generations, list) or not isinstance(curves, dict) or set(curves).difference(ANCHORS):
        raise ValueError("unexpected history format")
    previous = None
    for g in generations:
        current = g["generation"]
        if type(current) is not int or current < 0 or (previous is not None and current != previous + 1):
            raise ValueError("expected consecutive generations")
        if not isinstance(g.get("anchors", {}), dict) or set(g.get("anchors", {})).difference(ANCHORS):
            raise ValueError("unexpected anchor")
        previous = current


def daily(args):
    registry = json.loads(args.registry.read_text(encoding="utf-8-sig"))["screens"]
    tau2 = spread(registry)
    screens = []
    for path in args.ledgers:
        s = summary(read_ledger(path))
        screens.append(dict(**s, shrunk_score=shrunk(s["score"], s["se"], tau2)))
    history = json.loads(args.history.read_text(encoding="utf-8-sig"))
    generations, curves = history["generations"], history.get("curves", {})
    check_history(generations, curves)

    def load(path):
        return summary(read_ledger(args.history.parent / path))

    latest = generations[-1] if generations else {}
    predecessor = load(latest["predecessor"]) if "predecessor" in latest else None
    anchors = {}
    for anchor in ANCHORS:
        matches = [load(g["anchors"][anchor]) if anchor in g.get("anchors", {}) else None for g in generations]
        scores = [m["score"] if m else None for m in matches]
        decline = drop(scores, predecessor["score"] if predecessor else None, args.drop_limit)
        anchors[anchor] = dict(scores=scores, latest=matches[-1] if matches else None, drop=decline,
                               cusum=cusum(scores, args), slope=slope(curves.get(anchor, []), load, args))
    limits = {k: v for k, v in vars(args).items() if k not in ("history", "registry", "ledgers")}
    return dict(schema="DG1-1", generation=latest.get("generation"), parameters=limits, screens=screens,
                registry_size=len(registry), tau=math.sqrt(tau2), predecessor=predecessor, anchors=anchors,
                progress=progress(generations, load, args))


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("ledgers", type=Path, nargs="*", help="separate screen ledgers in display order")
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True, help="one player family and layout regime")
    parser.add_argument("--cusum-reference", choices=["first", "mean3"], required=True)
    for key in ("slope-points", "progress-span", "progress-games", "progress-streak", "cusum-min"):
        parser.add_argument("--" + key, type=int, required=True)
    for key in ("drop-limit", "slope-min", "floor-elo", "cusum-k", "cusum-h"):
        parser.add_argument("--" + key, type=float, required=True)
    parser.add_argument("--prediction-fraction", type=Fraction, required=True)
    args = parser.parse_args(argv)
    args.prediction_fraction = float(args.prediction_fraction)
    if not all(math.isfinite(v) for v in vars(args).values() if isinstance(v, float)):
        parser.error("thresholds must be finite")
    if not (0 <= args.drop_limit <= 1 and args.slope_points >= 3 and args.progress_span > 0
            and args.progress_games >= 2 and args.progress_streak > 0 and 0 < args.prediction_fraction <= 1
            and args.cusum_min >= 3 and 0 <= args.cusum_k < 1 and args.cusum_h > 0):
        parser.error("invalid tripwire parameters")
    return args


if __name__ == "__main__":
    try:
        print(json.dumps(daily(arguments(sys.argv[1:])), allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
        sys.exit("invalid or unavailable daily report input")

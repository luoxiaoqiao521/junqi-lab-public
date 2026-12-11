"""Team-score deltas with paired, layout-clustered intervals."""

from collections import Counter
from random import Random


def outcome(game, focal):
    result = game["result"]
    if game["plies"] <= 0 or not game["end_reason"]:
        raise ValueError("missing terminal metadata")
    if result == 4:
        return "truncated"
    if result == 3:
        return "draw"
    if result in (1, 2):
        return "win" if result == 1 + (focal & 1) else "loss"
    raise ValueError("invalid terminal result")


def scores(game, focal):
    return {"win": (1, 1), "draw": (0.5, 0.5), "loss": (0, 0), "truncated": (0, 1)}[outcome(game, focal)]


def delta(trial, single_move):
    old = trial["baseline"]
    new = trial["divergence"]["one_move"] if single_move else trial["native"]
    if not single_move and trial["divergence"] is None:
        if old != new:
            raise ValueError("the no-divergence pair differs")
        return 0, 0
    focal = trial["focal"]
    old_low, old_high = scores(old, focal)
    new_low, new_high = scores(new, focal)
    return new_low - old_high, new_high - old_low


def layout_deltas(blocks, single_move):
    values = []
    for block in blocks:
        pairs = [delta(pair, single_move) for pair in block["seats"] if not single_move or pair["divergence"]]
        values.append((sum(low for low, _ in pairs), sum(high for _, high in pairs), len(pairs)))
    return values


def ratio(values):
    count = sum(n for _, _, n in values)
    if not count:
        raise ValueError("no divergence points")
    return tuple(100 * sum(value[j] for value in values) / count for j in (0, 1))


def interval(values, samples, seed):
    rng = Random(seed)
    estimates = [[], []]
    for _ in range(samples):
        chosen = rng.choices(values, k=len(values))
        if any(n for _, _, n in chosen):
            for store, value in zip(estimates, ratio(chosen)):
                store.append(value)
    for store in estimates:
        store.sort()
    return [estimates[0][int(0.025 * (len(estimates[0]) - 1))],
            estimates[1][int(0.975 * (len(estimates[1]) - 1))]]


def measure(blocks, single_move, plan):
    values = layout_deltas(blocks, single_move)
    low, high = ratio(values)
    lo, hi = interval(values, plan["bootstrap_samples"], plan["bootstrap_seed"])
    eq = plan["equivalence_pp"]
    status = ("equivalent" if -eq <= lo <= hi <= eq else "positive" if lo > 0 else
              "negative" if hi < 0 else "inconclusive")
    return dict(estimate=(low + high) / 2, identified=[low, high], interval=[lo, hi], status=status,
                pairs=sum(n for _, _, n in values))


def estimates(blocks, plan):
    observed = [pair for block in blocks for pair in block["seats"]]
    changed = [pair for pair in observed if pair["divergence"]]
    counts = {arm: dict(Counter(outcome(pair[arm], pair["focal"]) for pair in observed))
              for arm in ("baseline", "native")}
    whole_transitions = Counter((outcome(pair["baseline"], pair["focal"]), outcome(pair["native"], pair["focal"]))
                                for pair in observed)
    divergence_transitions = Counter((outcome(pair["baseline"], pair["focal"]),
                                      outcome(pair["divergence"]["one_move"], pair["focal"])) for pair in changed)
    return dict(whole=measure(blocks, False, plan), divergence=measure(blocks, True, plan),
                outcomes=counts, blocks=len(blocks),
                whole_transitions={f"{old}->{new}": n for (old, new), n in sorted(whole_transitions.items())},
                divergence_transitions={f"{old}->{new}": n for (old, new), n in sorted(divergence_transitions.items())})

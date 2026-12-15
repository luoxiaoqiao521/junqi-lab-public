"""Aggregate only. The screen duration excludes time in the shared CPU queue."""
import statistics
from collections import defaultdict
import random
from records import HOME, OUT, C, rows, append, digest
from ladder import LADDER
from legacy import interval
from library import PANEL


def clustered_interval(pairs):
    # Resample whole deals, keeping both swapped games and all sampled roots together.
    groups = defaultdict(list)
    for pair in pairs:
        groups[pair["deal"]].append(pair["delta"])
    rng = random.Random(C["bootstrap_seed"])
    blocks = list(groups.values())
    n = C["bootstrap_repeats"]
    samples = sorted(statistics.fmean(d for _ in blocks for d in rng.choice(blocks)) for _ in range(n))
    return dict(deals=len(blocks), lower=samples[n//40], upper=samples[-1-n//40])


def projection(measured, pair_seconds):
    sim = {(r["stage"], r["elo"]): r for r in measured["simulations"]}
    forecasts = []
    for value in C["simulation"]["elos"]:
        screen, confirm = sim["S", value], sim["C", value]
        probability = screen["H1"]/screen["repeats"]
        expected = screen["mean"] + probability*confirm["mean"]
        forecasts.append(dict(elo=value, regular_pairs=expected, small_pairs=confirm["mean"],
                              regular_minutes=expected*pair_seconds/60, small_minutes=confirm["mean"]*pair_seconds/60))
    return forecasts


def summarize():
    measured = list(rows(OUT / "measurement.jsonl"))[-1]
    baseline, = rows(OUT / "baseline.jsonl")
    times = list(rows(OUT / "timings.jsonl"))
    screen = [t for t in times if t["label"] == "S"]
    if sum(t["games"] for t in screen) != measured["S"]["pairs"]*2:
        raise ValueError("incomplete timing for S")
    seconds = sum(t["wall_seconds"] for t in screen)
    aa = measured["aa"]
    pairs = list(rows(OUT / "continuations.jsonl"))
    deltas = [r["delta"] for r in pairs]
    cases = list(rows(PANEL))
    if not LADDER.exists():
        append(LADDER, [dict(event=0, seed=C["first_replay"], champion="v5rt", parent=None, elo_chain=[],
                             anchors=measured["anchors"], library_sha256=digest(PANEL))])
    trials = list(rows(OUT / "candidates.jsonl"))
    checks = [r["agreement400"] for r in trials if r["agreement400"] is not None]
    held = sum(r["seconds"] for r in rows(HOME / "blocks.jsonl"))
    meta = dict(event=sum(1 for _ in rows(OUT / "metrics.jsonl")), seed=C["simulation"]["seed"],
                held_seconds_to_summary=held, screen_minutes=seconds/60, verified=len(cases),
                verified_per_hour=len(cases)*3600/held, aa_false_accept=int(aa["S"]["decision"] == 1),
                aa_tests=1, audit_count=len(checks), agreement400=statistics.mean(checks) if checks else None,
                continuations=len(deltas), delta_interval=interval(deltas), by_deal=clustered_interval(pairs),
                baseline_hits=baseline["hits"],
                baseline_seconds=baseline["wall_seconds"], forecast=projection(measured, seconds/measured["S"]["pairs"]))
    append(OUT / "metrics.jsonl", [meta])
    print(meta)

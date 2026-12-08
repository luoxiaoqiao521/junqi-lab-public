"""Replay the frozen 120 four-dark trajectories and aggregate public conversion windows."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from math import floor
from pathlib import Path
from random import Random
import re
from statistics import mean, variance
import subprocess
from time import perf_counter

from c5b_review_ledger import POLICIES, ROOT, SEEDS, game_path, verify_panel


BASELINE, EVIDENCE = POLICIES
BOOTSTRAP_SEED = 12065824
RESAMPLES = 6000
REPLAY = re.compile(r"REPLAY PASS plies=(\d+) result=(\d+)")
SETTLEMENTS = ("win", "natural_draw", "counter_loss", "truncated")
REMAINING = {"min": 0, "p25": .25, "p50": .50, "p75": .75, "p90": .90, "max": 1}
PIECES = {"min": 0, "p10": .10, "p25": .25, "p50": .50, "max": 1}
THRESHOLDS = (6, 10, 15, 20)


def panel_paths(workspace, engine):
    paths, restored = [], 0
    for policy in POLICIES:
        for seed in SEEDS:
            path = game_path(workspace, policy, seed)
            if not path.is_file():
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(".restore")
                run([engine, "simulate", str(seed), temp, ROOT/"config/ruleset-selfplay.json",
                     ROOT/"config/observation.json", policy])
                temp.rename(path)
                restored += 1
            paths.append(path)
    verify_panel(workspace)
    for i in range(len(SEEDS)):
        with paths[i].open("rb") as a, paths[i+len(SEEDS)].open("rb") as b:
            old, new = json.loads(next(a)), json.loads(next(b))
        if any(old[key] != new[key] for key in ("layouts", "first")):
            raise ValueError("seed block differs in layouts or first seat")
    return paths, restored


def run(argv):
    process = subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace", check=False)
    if process.returncode:
        raise RuntimeError(f"{Path(argv[0]).name} exit={process.returncode}: {process.stderr.strip()}")
    return process.stdout


def read_native(raw):
    lines = iter(raw.splitlines())
    rows = {policy: [] for policy in POLICIES}
    for policy in POLICIES:
        for _ in SEEDS:
            replay = REPLAY.fullmatch(next(lines, ""))
            if not replay:
                raise ValueError(f"missing native REPLAY PASS in {policy}")
            row = json.loads(next(lines))
            if (row["plies"], row["result"]) != tuple(map(int, replay.groups())) or row["result"] not in (1, 2, 3, 4):
                raise ValueError("diagnostic disagrees with native replay terminal")
            check_windows(row)
            rows[policy].append(row)
        if sum(row["plies"] for row in rows[policy]) != POLICIES[policy]:
            raise ValueError("native replay plies drifted")
    if next(lines, None) is not None:
        raise ValueError("unexpected extra native replay output")
    return rows


def check_windows(row):
    windows = row["windows"]
    w3 = windows["W3"]
    strata = [windows[name] for name in ("W3_lt0", "W3_0to4", "W3_ge5")]
    locked = [item for item in strata if item["first"] >= 0]
    if len(locked) != int(w3["first"] >= 0) or sum(item["roots"] for item in strata) != w3["roots"]:
        raise ValueError("W3 strata do not partition first window and roots")
    if locked and {k: v for k, v in locked[0].items() if k != "roots"} != {
            k: v for k, v in w3.items() if k != "roots"}:
        raise ValueError("W3 cohort did not retain its first window")
    if windows["W1"]["roots"] != row["w1_played"] + row["w1_missed"]:
        raise ValueError("W1 selected/missed counts do not sum to W1 roots")
    for item in windows.values():
        first = item["first"]
        if first not in range(-1, row["plies"]) or (first < 0) != (item["result"] == "no_hit"):
            raise ValueError("unexpected local window settlement")


def percentile(ordered, fraction):
    if not ordered:
        return None
    at = (len(ordered) - 1) * fraction
    i = floor(at)
    return ordered[i] + (ordered[min(i+1, len(ordered)-1)] - ordered[i]) * (at-i)


def describe(values, fractions):
    values = sorted(values)
    return {**{name: percentile(values, f) for name, f in fractions.items()},
            "mean": mean(values) if values else None}


def deadlines(rows, plies):
    win = sum(r["plies"]<=plies and r["result"] in (1, 2) for r in rows)
    draw = sum(r["plies"]<=plies and r["result"]==3 for r in rows)
    truncated = sum(r["plies"]<=plies and r["result"]==4 for r in rows)
    return {"win": win, "draw": draw, "truncated": truncated, "unsettled": len(rows)-win-draw}


def game_summary(rows):
    ends = Counter(r["result"] for r in rows)
    first = sorted(r["first_exit"] for r in rows if r["first_exit"])
    return {
        "games": len(rows), "natural": ends[1]+ends[2]+ends[3], "decisive": ends[1]+ends[2],
        "natural_draw": ends[3], "truncated": ends[4], "total_plies": sum(r["plies"] for r in rows),
        "plies": describe((r["plies"] for r in rows), {"p50": .50, "p90": .90, "max": 1}),
        "by_100": deadlines(rows, 100), "by_140": deadlines(rows, 140),
        "first_exit_games": len(first), "first_exit_p50": percentile(first, .50),
        "w1_played": sum(r["w1_played"] for r in rows), "w1_missed": sum(r["w1_missed"] for r in rows),
        "small_public_singletons": sum(r["oracle_roots"] for r in rows),
        "small_public_oracle_wins": sum(r["oracle_wins"] for r in rows),
    }


def window_summary(rows, name):
    hits = [(r, r["windows"][name]) for r in rows if r["windows"][name]["first"]>=0]
    ends = Counter(w["result"] for _, w in hits)
    n_hit = len(hits)
    points = ends["win"] + .5 * ends["natural_draw"]
    degraded = Counter(w["result"] for _, w in hits if w["degraded"])
    return {
        "n_hit": n_hit, "games": len(rows), "hit_rate": n_hit/len(rows),
        "root_hits": sum(r["windows"][name]["roots"] for r in rows),
        **{label: ends[label] for label in SETTLEMENTS},
        "score_lower": points/n_hit if n_hit else None,
        "score_upper": (points+ends["truncated"])/n_hit if n_hit else None,
        "remaining_plies": describe((r["plies"]-w["first"] for r, w in hits), REMAINING),
        "win_by_100": sum(r["plies"]<=100 and w["result"]=="win" for r, w in hits),
        "win_by_140": sum(r["plies"]<=140 and w["result"]=="win" for r, w in hits),
        "setbacks": sum(w["setbacks"] for _, w in hits),
        "setback_games": sum(w["setbacks"]>0 for _, w in hits),
        "degraded_games": sum(degraded.values()),
        "after_degradation": {label: degraded[label] for label in SETTLEMENTS},
        "quiet_draw_games": sum(r["no_progress_draw"] for r, _ in hits),
    }


def pieces_summary(rows):
    milestones = {
        "first_exit": [r["first_exit_pieces"] for r in rows if r["first_exit_pieces"]>=0],
        "first_W3": [r["w3_entry_pieces"] for r in rows if r["w3_entry_pieces"]>=0],
        "decisive": [r["final_pieces"] for r in rows if r["result"] in (1, 2)],
        "quiet_draw": [r["final_pieces"] for r in rows if r["no_progress_draw"]],
    }
    return {
        "minimum_per_game": describe((r["minimum"] for r in rows), PIECES),
        "milestones": {name: {"n": len(xs), "p50": percentile(sorted(xs), .50)} for name, xs in milestones.items()},
        "threshold_roots": {str(cap): sum(r["small_roots"][i] for r in rows) for i, cap in enumerate(THRESHOLDS)},
    }


def summarize(rows):
    return {
        "games": game_summary(rows),
        "windows": {name: window_summary(rows, name) for name in rows[0]["windows"]},
        "pieces": pieces_summary(rows),
    }


def deltas(old, new, prefix=""):
    """Yield evidence minus baseline, with the conservative score-difference endpoints."""
    for key, value in old.items():
        if key=="games" and isinstance(value, int):
            continue
        label = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            yield from deltas(value, new[key], label)
        else:
            base = old[{"score_lower": "score_upper", "score_upper": "score_lower"}.get(key, key)]
            yield label, new[key]-base if base is not None and new[key] is not None else None


def paired(rows, summaries):
    rng = Random(BOOTSTRAP_SEED)
    n = len(SEEDS)
    observed = dict(deltas(summaries[BASELINE], summaries[EVIDENCE]))
    samples = defaultdict(list)
    for _ in range(RESAMPLES):
        ids = rng.choices(range(n), k=n)
        old, new = (summarize([rows[policy][i] for i in ids]) for policy in POLICIES)
        for label, delta in deltas(old, new):
            if delta is not None:
                samples[label].append(delta)
    intervals = {}
    for label, estimate in observed.items():
        draws = sorted(samples[label])
        intervals[label] = {
            "delta": estimate, "resamples_defined": len(draws),
            "percentile_95": [percentile(draws, .025), percentile(draws, .975)] if len(draws)==RESAMPLES else None,
            "conditional_on_defined_95": [percentile(draws, .025), percentile(draws, .975)]
            if 0<len(draws)<RESAMPLES else None,
        }
    intervals["games.plies.mean"]["paired_block_variance"] = variance(
        new["plies"]-old["plies"] for old, new in zip(rows[BASELINE], rows[EVIDENCE], strict=True))
    return {"seed_blocks": n, "resamples": RESAMPLES, "rng_seed": BOOTSTRAP_SEED,
            "direction": f"{EVIDENCE} minus {BASELINE}", "metrics": intervals}


def c4a_background(folder):
    summary = folder/"summary.json"
    if not summary.is_file():
        return None
    manifest = json.loads(summary.read_bytes())
    result = {}
    for mode in ("dark", "reveal"):
        for arm in ("A00", "A01", "A10", "A11"):
            paths = [folder/f"{mode}-{seed}-{seat}-{arm}.json"
                     for seed in range(12062000,12062024) for seat in range(4)]
            if not all(p.is_file() for p in paths):
                return None
            rows = [json.loads(p.read_bytes()) for p in paths]
            n = manifest[mode]["result"]["games_per_arm"]
            if n!=len(rows) or any(r["type"]!="end" for r in rows):
                raise ValueError("C4a local summary does not contain the expected frozen games")
            result[f"{mode}_{arm}"] = {"games": n, "by_100": deadlines(rows, 100), "by_140": deadlines(rows, 140),
                                      "truncated_total": sum(r["result"]==4 for r in rows),
                                      "truncated_at_400": sum(r["result"]==4 and r["plies"]==400 for r in rows)}
    return result


def public_examples(rows):
    examples = {}
    for policy, games in rows.items():
        picked = {}
        for name in games[0]["windows"]:
            hit = next((r["windows"][name] for r in games if r["windows"][name]["first"]>=0), None)
            if hit:
                picked[name] = {"ply_before": hit["first"], "public_key": hit["key"]}
        examples[policy] = picked
    return examples


def format_json(value, depth=0):
    compact = json.dumps(value, sort_keys=True)
    if not isinstance(value, dict) or depth>=4 or len(compact)<=300:
        return compact
    indent = "  "*depth
    entries = [f"{indent}  {json.dumps(key)}: {format_json(item, depth+1)}" for key, item in sorted(value.items())]
    return "{\n" + ",\n".join(entries) + f"\n{indent}}}"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT/"build/c5b")
    parser.add_argument("--engine", type=Path, default=ROOT/"build/junqi.exe")
    parser.add_argument("--diagnostic", type=Path, default=ROOT/"build/p0_3_conversion.exe")
    parser.add_argument("--output", type=Path, default=ROOT/"docs/review_inputs/p0-3-conversion-diagnostics.json")
    args = parser.parse_args()
    paths, restored = panel_paths(args.workspace, args.engine.resolve())
    start = perf_counter()
    rows = read_native(run([args.diagnostic.resolve(), *paths]))
    print(f"PASS native replay and diagnostics 120/120 roots={sum(POLICIES.values())} "
          f"seconds={perf_counter()-start:.3f}", flush=True)
    summaries = {policy: summarize(games) for policy, games in rows.items()}
    aggregate = {
        "schema": 1, "new_games": 0, "restored_frozen_games": restored,
        "native_replays": {policy: len(games) for policy, games in rows.items()},
        "cohorts": summaries, "paired": paired(rows, summaries),
        "pieces_combined": pieces_summary(rows[BASELINE]+rows[EVIDENCE]),
        "c4a_summary_only": c4a_background(ROOT/"build/c4a-prior-and-cost/pairs"),
        "examples": public_examples(rows),
    }
    args.output.write_bytes((format_json(aggregate)+"\n").encode("utf-8"))
    print(f"PASS aggregate and paired intervals total_seconds={perf_counter()-start:.3f}")


if __name__=="__main__":
    main()

"""Independent clockwise confirmation of the 250k-node proof hook."""

import json
from pathlib import Path
from random import Random
import sys
from time import perf_counter

import effect_250k as benchmark


FIRST = 2160826000
TARGET = 250
LOCK_SECONDS = 2100
BOOTSTRAP_SEED = 2160826837
DIRECTORY = benchmark.WORK / "confirm-250k"
DISCOVERY = benchmark.WORK / "effect-250k"
NB_RECORDS = Path("D:/junqi-lab/build/nb/diagnostic/runs.jsonl")


def read_rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []


def prepare():
    frozen = json.loads((DISCOVERY / "inputs.json").read_bytes())
    for path in (benchmark.ENGINE, benchmark.WORK / "effect_250k.cpp"):
        if benchmark.digest(path)!=frozen["files"][path.name]:
            raise ValueError(f"original native evaluator fingerprint differs: {path.name}")
    plan = benchmark.manifest()
    paths = [DISCOVERY / "runs.jsonl", NB_RECORDS,
             *(benchmark.WORK / stage / "runs.jsonl" for stage in ("direction","decision"))]
    prior_openings = {row["game"]["opening"] for row in read_rows(paths[0])}
    prior_openings.update(row["opening"] for row in read_rows(paths[1]))
    for path in paths[2:]:
        prior_openings.update(game["opening"] for row in read_rows(path) for game in row["shadow"])
    plan.update(schema="dp-250k-confirmation-v1", first=FIRST, game_limit=None, target_points=TARGET,
                cpu_lock_seconds=LOCK_SECONDS, bootstrap_seed=BOOTSTRAP_SEED,
                criterion="per-game 95% interval excludes 0 or lies in [-2,+2] pp",
                prior_records=[benchmark.digest(path) for path in paths],
                discovery_inputs=benchmark.digest(DISCOVERY / "inputs.json"))
    plan["files"][Path(__file__).name] = benchmark.digest(Path(__file__))
    return plan, prior_openings


def layout_intervals(groups):
    layouts = [(sum(x[0] for x in group),sum(x[1] for x in group),len(group)) for group in groups]
    numerator = sum(lo+hi for lo,hi,_ in layouts)
    points = sum(n for _,_,n in layouts)
    if not points:
        return dict(per_change=None, per_game=None)
    per_change = dict(estimate_pp=50*numerator/points,interval_pp=None)
    per_game = dict(estimate_pp=50*numerator/len(layouts),interval_pp=None)
    if sum(n>0 for _,_,n in layouts)<2:
        return dict(per_change=per_change, per_game=per_game)
    rng = Random(BOOTSTRAP_SEED)
    change_lo, change_hi, game_lo, game_hi = [], [], [], []
    for _ in range(10000):
        sampled = rng.choices(layouts,k=len(layouts))
        lo = 100*sum(row[0] for row in sampled)
        hi = 100*sum(row[1] for row in sampled)
        count = sum(row[2] for row in sampled)
        game_lo.append(lo/len(layouts))
        game_hi.append(hi/len(layouts))
        if count:
            change_lo.append(lo/count)
            change_hi.append(hi/count)
    for result,lo,hi in ((per_change,change_lo,change_hi),(per_game,game_lo,game_hi)):
        result["interval_pp"] = [sorted(lo)[int(.025*len(lo))],sorted(hi)[int(.975*len(hi))]]
    return dict(per_change=per_change, per_game=per_game)


def summarize(rows):
    groups, combined = benchmark.layout_stats(rows)
    combined.update(layout_intervals(groups))
    combined["profiles"] = {}
    for profile in benchmark.PROFILES:
        profile_groups, stats = benchmark.layout_stats([r for r in rows if r["game"]["profile"]==profile])
        combined["profiles"][profile] = dict(stats,**layout_intervals(profile_groups))
    interval = combined["per_game"]["interval_pp"] if combined["per_game"] else None
    combined["decisive"] = bool(interval and (interval[0]>0 or interval[1]<0 or -2<=interval[0]<=interval[1]<=2))
    return combined


def run_block():
    started = perf_counter()
    DIRECTORY.mkdir(exist_ok=True)
    (DIRECTORY / "specs").mkdir(exist_ok=True)
    plan, prior_openings = prepare()
    inputs, log, blocks = (DIRECTORY / name for name in ("inputs.json","runs.jsonl","blocks.jsonl"))
    if inputs.exists() and json.loads(inputs.read_bytes())!=plan:
        raise ValueError("confirmation inputs differ on resume")
    inputs.write_text(json.dumps(plan,indent=2),encoding="utf-8")
    fingerprint = benchmark.digest(inputs)
    rows, history = read_rows(log), read_rows(blocks)
    if [row["game"]["seed"] for row in rows]!=list(range(FIRST,FIRST+len(rows))) or any(
        row["inputs_sha256"]!=fingerprint or row["game"]["opening"] in prior_openings for row in rows
    ):
        raise ValueError("confirmation layout or input fingerprint mismatch")
    if history and history[-1]["games"]!=len(rows):
        raise ValueError("confirmation checkpoint lacks a completed timing block")
    used = sum(row["seconds"] for row in history)
    deadline = started+min(740,LOCK_SECONDS-used-7)-6
    if sum(row["evaluated"] for row in rows)<TARGET and perf_counter()<deadline:
        benchmark.prepare(deadline)
        original_shadow = benchmark.shadow

        def fresh_shadow(seed):
            row = original_shadow(seed)
            if row["opening"] in prior_openings:
                raise ValueError("confirmation reused a prior opening")
            return row

        benchmark.shadow = fresh_shadow
        benchmark.collect(rows,fingerprint,deadline)
    stats = summarize(rows)
    elapsed = perf_counter()-started
    with blocks.open("a",encoding="utf-8") as stream:
        print(json.dumps(dict(seconds=elapsed,games=len(rows))),file=stream)
    stats.update(seconds=used+elapsed, inputs_sha256=fingerprint, runs_sha256=benchmark.digest(log))
    (DIRECTORY / "summary.json").write_text(json.dumps(stats,indent=2),encoding="utf-8")
    print(json.dumps(stats),flush=True)


if __name__ == "__main__":
    benchmark.FIRST, benchmark.TARGET = FIRST, TARGET
    benchmark.DIRECTORY = DIRECTORY
    benchmark.GAMES = sys.maxsize-FIRST
    run_block()

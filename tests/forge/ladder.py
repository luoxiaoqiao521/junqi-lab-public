"""Resumable forge-only comparison. Fresh deals for each stage and any 400-pair cross-check."""
from concurrent.futures import ThreadPoolExecutor
import os
import time
import re
from records import OUT, C, append, rows, invoke, metadata, digest
from measure import bins, sequential, elo
from library import PANEL, bench
from diagnostics import diagnose

LADDER = OUT / "ladder.jsonl"


def champion():
    entries = list(rows(LADDER))
    if not entries:
        raise ValueError("initialize V5 measurements first")
    return entries[-1]


def next_stage(stages, small):
    if not stages:
        return "C" if small else "S"
    if "C" not in stages and stages["S"]["decision"] == 1:
        return "C"
    return None


def clock_nodes(base_nodes, our_nps, champion_nps):
    if min(base_nodes, our_nps, champion_nps) <= 0:
        raise ValueError("empty speed measurement")
    return max(1, round(base_nodes * our_nps / champion_nps))


def calibrated(panel, player, path):
    if not path.exists():
        return bench(panel, player, False, C["nodes"], path)
    r, = rows(path)
    if (r["player"], r["config_hash"], r["program"]) != (player, metadata()["config_hash"], metadata()["program"]):
        raise ValueError("stale calibration")
    return r


def match_pair(run, deal):
    def game(team):
        row = invoke("play", deal, team, run["candidate"], run["champion"], *run["budgets"])[0]
        return diagnose(row)
    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(game, (0, 1)))


def play_stage(run, name):
    offset = {"S": 0, "C": C["S"]["cap"], "audit": C["S"]["cap"]+C["C"]["cap"]}[name]
    cap = C["confirmation_pairs"] if name == "audit" else C[name]["cap"]
    first = run["seed"]+offset
    path = OUT / f"{run['id']}-{name}.jsonl"
    pairs = []
    for event, r in enumerate(rows(path)):
        if r["seed"] != first+event or r["run"] != run:
            raise ValueError("series fingerprint or order differs")
        pairs.extend(bins(r["games"]))
    result = sequential(name, pairs) if pairs and name != "audit" else {}
    width = max(1, C["workers"]//2)
    while not result.get("decision") and len(pairs)<cap:
        if float(os.environ["FG_DEADLINE"]) - time.monotonic() < 120:
            return None
        batch = range(first+len(pairs), first+min(cap,len(pairs)+width))
        with ThreadPoolExecutor(width) as pool:
            for deal, games in zip(batch, pool.map(lambda d: match_pair(run, d), batch), strict=True):
                item = dict(run=run, games=games, seed=deal, event=deal-first, stage=name)
                if result.get("decision"):
                    append(OUT / "surplus.jsonl", [item])
                    continue
                append(path, [item])
                pairs.extend(bins(games))
                if name != "audit":
                    result = sequential(name, pairs)
    net = sum(pairs) - 2*len(pairs)
    if name == "audit":
        result = dict(decision=(net > 0)-(net < 0), pairs=len(pairs))
    return dict(result, elo=elo(pairs), first=first, series_hash=digest(path))


def start(run_id, candidate, seed, timed, odds, audit):
    if not re.fullmatch("[a-z0-9_-]+", run_id) or odds < 1 or seed <= 0:
        raise ValueError("invalid run")
    if any(r["id"] == run_id for r in rows(OUT / "candidates.jsonl")):
        raise ValueError("finished run id")
    active = champion()
    directory = OUT / ("trial-" + run_id)
    directory.mkdir(exist_ok=True)
    panel = list(rows(PANEL))
    if len(panel) < C["library_min"] or any(
            r[k] != metadata()[k] for r in panel for k in ("rules_hash", "observation_hash", "layout_hash")):
        raise ValueError("library incomplete")
    baseline = calibrated(panel, active["champion"], directory / "champion.jsonl")
    trial = calibrated(panel, candidate, directory / "candidate.jsonl")
    n = clock_nodes(C["nodes"], trial["nps"], baseline["nps"]) if timed else C["nodes"]
    return dict(id=run_id, candidate=candidate, champion=active["champion"], seed=seed, timed=timed,
                budgets=[n, C["nodes"]*odds], odds=odds, audit=audit, panel_hash=digest(PANEL),
                library=[trial["hits"], baseline["hits"], len(panel)], program=metadata()["program"],
                config_hash=metadata()["config_hash"])


def run_trial(run, started):
    stages = {}
    small = run["candidate"] in C["expected_small"]
    while name := next_stage(stages, small):
        stages[name] = play_stage(run, name)
        if stages[name] is None:
            return False
    selected = stages.get("C", stages.get("S"))
    agreement = None
    if run["audit"]:
        stages["audit"] = play_stage(run, "audit")
        if stages["audit"] is None:
            return False
        if selected["decision"] and stages["audit"]["decision"]:
            agreement = selected["decision"] == stages["audit"]["decision"]
    accepted = "C" in stages and selected["decision"] == 1
    previous = champion()
    history = OUT / ("trial-"+run["id"]) / "blocks.jsonl"
    held = sum(r["seconds"] for r in rows(history)) + time.monotonic()-started
    entry = dict(run, stages=stages, accepted=accepted, agreement400=agreement, held_minutes=held/60,
                 event=sum(1 for _ in rows(OUT / "candidates.jsonl")))
    append(OUT / "candidates.jsonl", [entry])
    if accepted and not run["timed"] and run["odds"] == 1:
        append(LADDER, [dict(parent=run["champion"], champion=run["candidate"], seed=run["seed"],
                             event=previous["event"]+1, run=run["id"], elo_chain=previous["elo_chain"]+[selected["elo"]])])
    return True

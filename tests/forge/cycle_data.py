"""V2 hour, append-only batches. One row per pair with full local evidence and a separate compact index."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import subprocess
import time
from ladder import clock_nodes
from measure import bins, elo, sequential
from records import C, OUT, rows, append, invoke, metadata

P = C["cycle"]
INDEX = OUT / "batches.jsonl"
CANDIDATES = P["candidates"]
QUICK = OUT / "quick.jsonl"
EPOCH = OUT / "start.jsonl"
RESULTS = OUT / "results.jsonl"


def batch_size(pair_seconds, expected):
    if min(pair_seconds, expected) <= 0:
        raise ValueError("empty runtime estimate")
    k = int(P["seconds"][2] / pair_seconds / expected)
    return min(6, k) if k >= 3 else 0


def validate():
    if C["rules"] != "config/ruleset-selfplay-cw-v2.json" or C["observation"] != "tests/forge/observation-full-v2.json":
        raise ValueError("the cycle requires V2 full observation")
    if len(CANDIDATES) != batch_size(P["pair_ms"]/1000, P["expected_pairs_centi"]/100):
        raise ValueError("candidate batch incompatible with forecast")
    if P["seed_stride"] < C["S"]["cap"]+C["C"]["cap"] or len(set(CANDIDATES)) != len(CANDIDATES):
        raise ValueError("overlapping schedules")
    if not invoke("check")[0]["ok"] or not invoke("fixtures")[0]["ok"]:
        raise ValueError("native controls failed")


def quick():
    validate()
    text = "".join(f"{P['probe_seed']+i} 0\n" for i in range(P["probe_roots"]))
    base, audit, trial = [invoke("bench", name, C["nodes"], mode, stdin=text)
                          for name, mode in (("v5rt", 0), ("G2", 2), ("G2", 0))]
    for a, b, c in zip(base, audit, trial, strict=True):
        if any(a[k] != b[k] or a[k] != c[k] for k in ("deal", "ply", "depth", "nodes", "root", "move")):
            raise ValueError("G2 changed equal-node choice")
    nps = [sum(r["nodes"] for r in data)/sum(r["seconds"] for r in data) for data in (base, trial)]
    if len(base) != P["probe_roots"] or not all(r["comparisons"] for r in audit):
        raise ValueError("incomplete G2 check")
    result = dict(event=0, seed=P["probe_seed"], nps=nps, roots=len(base), nodes=clock_nodes(C["nodes"], *nps[::-1]),
                  exact=sum(r["comparisons"] for r in audit))
    append(QUICK, [dict(result, control=base, audit=audit, timed=trial)])
    print("G2", result, flush=True)


def matchup(name, stage):
    n = C["nodes"]
    if name in ("aa", "known", "anchor", "double"):
        a, b = {"aa": (n,n), "known": (n,n//2), "anchor": (n,n), "double": (n*2,n)}[name]
        return P[name+"_seed"], "v5rt", "v4" if name=="anchor" else "v5rt", a, b
    first = P["candidate_seed"]+CANDIDATES.index(name)*P["seed_stride"]
    if name == "G2":
        bench, = rows(QUICK)
        if any(bench[k] != metadata()[k] for k in ("program", "config_hash", "rules_hash", "observation_hash")):
            raise ValueError("changed clock calibration")
        n = bench["nodes"]
    return first+(C["S"]["cap"] if stage=="C" else 0), name, "v5rt", n, C["nodes"]


def progress():
    latest = {}
    for b in rows(INDEX):
        if any(b[k] != metadata()[k] for k in ("program","config_hash","rules_hash","observation_hash")):
            raise ValueError("changed cycle inputs")
        latest[b["name"], b["stage"]] = b
    return latest


def data_path(event):
    return OUT / f"batch-{event:03d}.jsonl"


def all_games():
    for b in rows(INDEX):
        for pair in rows(data_path(b["event"])):
            for g in pair["games"]:
                yield b, g


def dispatch(jobs):
    def evaluate(job):
        if time.monotonic() >= float(os.environ["FG_DEADLINE"]):
            return None
        try:
            return invoke("play", *job)[0]
        except subprocess.TimeoutExpired:
            return None

    completed = {}
    with ThreadPoolExecutor(C["workers"]) as pool:
        tasks = {pool.submit(evaluate, job): job[:2] for job in jobs}
        for task in as_completed(tasks):
            result = task.result()
            if result is not None:
                completed[tasks[task]] = result
    return completed


def batch(name, stage, count, deadline):
    started = time.monotonic()
    previous = progress().get((name,stage), {})
    prior = previous.get("scores", [])
    seed, a, b, na, nb = matchup(name, stage)
    first = seed+len(prior)
    event = sum(1 for _ in rows(INDEX))
    jobs = [(d, t, a, b, na, nb) for d in range(first,first+count) for t in (0,1)]
    os.environ["FG_DEADLINE"] = str(deadline)
    games = dispatch(jobs)
    os.environ["FG_DEADLINE"] = str(float(os.environ["FG_BLOCK"])-1)
    scores, pairs = list(prior), []
    for deal in range(first,first+count):
        found = [games[deal,t] for t in (0,1) if (deal,t) in games]
        if not found:
            continue
        if len(found)==2 and deal==seed+len(scores):
            scores.extend(bins(found))
        pairs.append(dict(seed=deal, event=deal-first, batch=event, games=found))
    result = sequential(stage, scores) if scores else dict(pairs=0, llr=0., decision=0, bins=[0]*5)
    if name in ("aa","known","anchor"):
        result["pairs"] = len(scores)
    used = scores[:result["pairs"]]
    append(data_path(event), pairs)
    item = dict(event=event, seed=first, name=name, stage=stage, scores=used, elo=elo(used) if used else None,
                requested=count, completed=len(games), surplus=len(scores)-len(used), seconds=time.monotonic()-started,
                elapsed=time.monotonic()-float(os.environ["FG_START"]), nodes=[na,nb], **result)
    append(INDEX, [item])
    print(name, stage, item["pairs"], round(item["llr"],4), item["decision"], "batch seconds",
          round(item["seconds"],1), "games", len(games), flush=True)
    return len(games)==2*count


def statistics_for(name, stage="S"):
    batches = [r for r in rows(INDEX) if (r["name"], r["stage"]) == (name,stage)]
    if not batches:
        return dict(status="not_run", pairs=0, minutes=0, elo=None, llr=None)
    final = batches[-1]
    n = final["pairs"]
    wdl, tags, endings, evidence = Counter(), Counter(), Counter(), Counter()
    identical, triggered, proof, reveals, plies = True, 0, 0, 0, 0
    for b in batches:
        for pair in rows(data_path(b["event"])):
            if pair["seed"] >= batches[0]["seed"]+n:
                continue
            x,y = pair["games"]
            if name == "aa":
                identical &= x["turns"] == y["turns"] and x["result"] == y["result"]
            for g in (x,y):
                wdl[g["a_score"]] += 1
                endings[g["end"]] += 1
                plies += g["plies"]
                for t in g["turns"]:
                    tags[t["hindsight"]["tag"]] += 1
                    evidence[t["hindsight"]["evidence"]] += 1
                    triggered += t["decision"]["triggers"]
                    proof += t["decision"]["proof_nodes"]
                    reveals += int(bool(t["hindsight"]["revealed"]))
    cap = P["cap"] if stage=="S" else C["C"]["cap"]
    status = {1:"H1", -1:"H0", 0:"undecided" if n>=cap else "not_run"}[final["decision"]]
    if name in ("aa","known","anchor"):
        status = "fixed" if n==P[name+"_pairs"] else "not_run"
    return dict(status=status, pairs=n, minutes=sum(b["seconds"] for b in batches)/60, elo=final["elo"],
                llr=final["llr"], decision=final["decision"], wdl=[wdl[1],wdl[.5],wdl[0]], identical=identical,
                tags=tags, endings=endings, evidence=evidence, proof_nodes=proof, triggers=triggered,
                reveals=reveals, plies=plies, nodes=final["nodes"], score=sum(final["scores"])/(4*n) if n else None)

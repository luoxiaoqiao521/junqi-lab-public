"""One V2 follow-up cycle. Keep the pilot, build and streaming blocks on one monotonic clock."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
import random
import statistics
import subprocess
import sys
import time
from cycle_data import batch_size
from diagnostics import diagnose
from library import moves_text
from measure import bins
from packet import interval
from records import C, OUT, append, digest, invoke, rows
from round_gates import GATES, SEARCH, curve, run
from round_panel import R, B3, PANEL, CLOSE, PROFILE, START, BEFORE, pilot
from stream import P, Series, SENTINELS, TRIALS, controls, guard

SUMMARY = OUT/"cycles.jsonl"
LADDER = OUT/"ladder.jsonl"
LOSSES = OUT/"losses.jsonl"
FIT = OUT/"calibration.jsonl"
NEXT = OUT/"confirmation.jsonl"


def entrants():
    return [r["name"] for r in rows(GATES) if r["status"]=="enter"]


def play():
    guard()
    close, = rows(CLOSE)
    if not close["passed"]:
        old, = rows(BEFORE/"cycles.jsonl")
        prior, = old["carry"]
        return Series("G2",prior["next_seed"],"v5rt","C",prior["scores"],prior["nodes"]).run()
    if len(list(rows(GATES)))!=R["slots"]:
        raise ValueError("missing admission gate")
    done = {r["name"] for r in rows(TRIALS)}
    for name in entrants():
        first = R["seed"]+P["seed_stride"]*SEARCH.index(name)
        if name not in done and not Series(name,first).run():
            return False
    return True


def games(including_controls=False):
    if including_controls:
        sentinel, = rows(SENTINELS)
        yield from sentinel["stream"]["games"]
    for entry in rows(TRIALS):
        for pair in rows(OUT/f"matches-{entry['name']}-{entry['stage']}.jsonl"):
            yield from pair["games"]


def calibrate():
    if FIT.exists():
        return
    data = list(games(True))
    deals = sorted({g["deal"] for g in data})
    held = set(random.Random(C["bootstrap_seed"]).sample(deals,round(len(deals)*P["hold_percent"]/100)))
    lines = []
    for g in data:
        moves = moves_text(t["decision"]["move"] for t in g["turns"])
        lines.append(f"{g['deal']} {g['plies']} {int(g['deal'] in held)} {moves}\n")
    phases = invoke("calibrate",stdin="".join(lines))
    error = sum(r["brier"]*r["held"] for r in phases)/sum(r["held"] for r in phases)
    append(FIT,[dict(seed=C["bootstrap_seed"],event=0,games=len(data),deals=len(deals),hold=len(held),
                     plies=sum(g["plies"] for g in data),phases=phases,brier=error)])


def sample():
    if LOSSES.exists():
        return
    losses = [g for g in games() if g["B"]=="v51" and g["a_score"]==1]
    selected = random.Random(P["judge_seed"]).sample(losses,min(len(losses),P["judge_games"]))
    with ThreadPoolExecutor(P["judge_games"]) as pool:
        for i,r in enumerate(pool.map(diagnose,selected)):
            append(LOSSES,[dict(r,seed=r["deal"],event=i)])


def analysis():
    labels, ends = Counter(),Counter()
    for g in rows(LOSSES):
        for t in g["turns"]:
            j = t["decision"]["judge"]
            if j["strict"] and j["team"]!=g["a_team"]:
                labels[t["hindsight"]["tag"]] += 1
    for g in games():
        if g["a_score"]<.5:
            continue
        phase = sum(g["plies"]>=v for v in P["phase_ends"])
        reason = "flag" if g["turns"][-1]["hindsight"]["tag"] in ("bomb_flag","flag_taken") else "exhausted"
        if g["end"]!=1:
            reason = "quiet71" if g["end"]==2 else "other"
        kind = "loss" if g["a_score"]==1 else "draw"
        ends[f"{kind}-{reason}-{phase}"] += 1
    report = {}
    for r in rows(TRIALS):
        data = list(rows(OUT/f"matches-{r['name']}-{r['stage']}.jsonl"))
        scores = [bins(p["games"])[0] for p in data]
        points = [[p["pairs"],p["llr"]] for p in data if p["pairs"]%10==0 or p is data[-1]]
        report[r["name"]] = dict(trace=points,elo=r["elo"],ci=interval(scores),
                                 triggers=sum(t["decision"]["triggers"] for p in data for g in p["games"] for t in g["turns"]))
    return dict(loss_labels=labels,endings=ends,series=report)


def forecast(trials):
    completed = [r for r in trials if r["stage"]=="S"]
    if not completed:
        return dict(k=None)
    total = sum(r["pairs"] for r in completed)
    seconds = sum(r["seconds"] for r in completed)/total
    expected = statistics.fmean(r["pairs"] for r in completed)
    return dict(mean_pairs=expected,pair_seconds=seconds,k=batch_size(seconds,expected))


def confirmation():
    # An S result can nominate a candidate, never supply C observations.
    cycle, = rows(SUMMARY)
    admitted = [r for r in cycle["trials"] if r["stage"]=="S" and r["decision"]==1]
    records = []
    if cycle["cycle_verdict"]=="productive":
        for r in admitted:
            seed = r["seed"]+C["S"]["cap"]
            records.append(dict(seed=seed,event=len(records),name=r["name"],champion=cycle["champion"],
                                source=digest(SUMMARY),next_seed=seed,stage="C",scores=[],llr=0,pairs=0))
    if not NEXT.exists():
        append(NEXT,records)
    for ref,item in zip(records,rows(NEXT),strict=True):
        if any(item[k]!=v for k,v in ref.items()):
            raise ValueError("changed confirmation queue")


def summary():
    start, = rows(START)
    close, = rows(CLOSE)
    sentinel, = rows(SENTINELS)
    gates = list(rows(GATES))
    trials = list(rows(TRIALS))
    ok = all(r["passed"] for r in sentinel["checks"].values())
    ok &= (len(gates)==R["slots"] and entrants()==[r["name"] for r in trials]) if close["passed"] else bool(trials)
    # Ruling 5 counts new S/C acceptances only. Ruling 6 closes last cycle's G2 independently.
    status = "invalid" if not ok else "productive" if any(r["decision"]==1 for r in trials) else "empty"
    prev, = rows(BEFORE/"cycles.jsonl")
    first, = rows(BEFORE/"results.jsonl")
    gate = dict(passed=close["passed"],ratio=close.get("ratio"),estimated=curve(close["ratio"]) if close["passed"] else None,
                old_elo=first["singles"]["G2"]["elo"],prior_count=prev["carry"][0]["pairs"],source=digest(CLOSE))
    ladder = [dict(seed=P["probe_seed"],event=0,parent=None,champion="v5rt",elo_chain=[])]
    if close["passed"] and ok:
        ladder.append(dict(seed=R["panel_seed"],event=1,parent="v5rt",champion="v51",path="equivalence",
                           elo_chain=[gate["estimated"]],estimated=True,source=digest(CLOSE)))
    if not LADDER.exists():
        append(LADDER,ladder)
    data = analysis()
    elapsed = time.monotonic()-start["start"]
    row = dict(seed=R["seed"],event=0,cycle_verdict=status,elapsed=elapsed,g2=gate,forecast=forecast(trials),
               ladder=digest(LADDER),champion=ladder[-1]["champion"],gates=gates,trials=trials,analysis=data,
               b3=digest(B3),panel=digest(PANEL),profile=digest(PROFILE),sentinel=digest(SENTINELS))
    append(SUMMARY,[row])
    confirmation()
    print("cycle",status,"champion",row["champion"],"elapsed",round(elapsed,2),row["forecast"],flush=True)
    return int(not ok or elapsed>=3600)


def locked(action):
    if action=="profile":
        pilot()
    elif action=="controls":
        controls()
    elif action=="gates":
        return run()
    elif action=="play":
        return 0 if play() else 3
    elif action=="diagnose":
        guard()
        calibrate()
        sample()
    else:
        raise ValueError("unknown step")
    return 0


def launch():
    if SUMMARY.exists():
        raise ValueError("second cycle already recorded")
    for action, path in (("profile",START),("controls",SENTINELS),("gates",None),("play",None),("diagnose",None)):
        if path and path.exists():
            continue
        if action=="gates" and not next(rows(CLOSE))["passed"]:
            continue
        while True:
            stamp = next(rows(START),None)
            env = dict(os.environ)
            if stamp:
                end = stamp["start"]+R["cutoff_seconds"]
                if time.monotonic()>=end-130:
                    return summary()
                env["FG_END"] = str(end)
            code = subprocess.call([sys.executable,"tests/forge/block.py",sys.executable,__file__,action],env=env)
            if code==0:
                break
            if code!=3:
                return code
    return summary()


if __name__=="__main__":
    if "FG_DEADLINE" not in os.environ:
        raise SystemExit("use forge.py second")
    sys.exit(locked(sys.argv[1]))

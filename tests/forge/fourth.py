"""Cycle four. Diagnose old losses first, then freeze exposures and gates before any S game."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
import random
import subprocess
import sys
import time
from records import C, HOME, OUT, ROOT, append, rows, digest, metadata, invoke
from flag_loss import F, OLD, STRICT, DIAG, START, losses, replay
from library import moves_text
from round_gates import BASE, gate, GATES
from round_panel import R, PANEL, probe, match_exact
from stream import P, Series, SENTINELS, TRIALS, control_run, verify_controls, guard
from third import one, done

CHAMP = "v51pack"
N = C["nodes"]
NAMES = ("D1","D2","G7")
TARGETS = dict(D1="direct",D2="rail",G7="all")
PLAN = OUT/"replies.jsonl"
EVIDENCE = OUT/"defences.jsonl"
TRAIN = OUT/"selfplay.jsonl"
FIT = OUT/"outcome.jsonl"
MODEL = ROOT/F["model"]
SUMMARY = OUT/"cycles.jsonl"


def exposure(item):
    cycle,g,loser = item
    raw, = invoke("exposure",stdin=replay(item))
    if raw["result"]!=g["result"] or raw["seed"]!=g["deal"]:
        raise ValueError("counterfactual replay changed a result")
    return dict(raw,cycle=cycle,loser=loser,a_team=g["a_team"])


def compare_evidence():
    # Keep proven rescues separate from lines which only work against the recorded attack.
    for i,(r,a,b) in enumerate(zip(rows(DIAG),rows(STRICT),rows(PLAN),strict=True)):
        if any(t[k]!=r[k] for t in (a,b) for k in ("event","seed","cycle","a_team","loser","result")):
            raise ValueError("misaligned loss archive")
        items = []
        for full,strict,line in zip(r["flags"],a["flags"],b["flags"],strict=True):
            if full["class"]!=strict["class"] or not full["capture"]==strict["capture"]==line["capture"]:
                raise ValueError("misaligned flag loss")
            alternatives = [x for x in (full,strict) if x["first"]>=0]
            proof = min(alternatives,key=lambda x:x["first"]) if alternatives else None
            uncertain = full["unknown"] and full["first"]<0
            outcome = ("proved" if proof else "none" if not uncertain or (line["first"]<0 and not line["unknown"])
                       else "line" if line["first"]>=0 else "unknown")
            pick = proof or (line if outcome=="line" else None)
            first = pick["first"] if pick else -1
            earlier = bool(proof and (full["earlier_unknown"] or uncertain) and
                           (line["first"]!=first or line["earlier_unknown"]))
            items.append(dict(line,first=first,save=pick["save"] if pick else None,status=outcome,
                              earlier_unknown=earlier,decisive=strict["first"],line_first=line["first"],
                              **{"class":full["class"]}))
        yield dict(seed=r["seed"],event=i,cycle=r["cycle"],loser=r["loser"],a_team=r["a_team"],flags=items)


def triggers(items,name):
    focus = TARGETS[name]
    flagged = [r for r in items if r["flags"]]
    all_events = [x for r in flagged for x in r["flags"]]
    matches = [x for x in all_events if focus=="all" or x["class"]==focus]
    return dict(target=focus,games=len(flagged),triggered=sum(any(x[name]>0 for x in r["flags"]) for r in flagged),
                total=len(all_events),events=sum(x[name]>0 for x in all_events),
                target_count=len(matches),target_hits=sum(x[name]>0 for x in matches),
                roots=sum(x["roots"] for x in all_events),active=sum(x[name] for x in all_events))


def complete_diagnosis():
    if EVIDENCE.exists():
        return
    archive = list(losses())
    if not DIAG.exists() or len(archive)!=sum(1 for _ in rows(DIAG)):
        raise ValueError("incomplete defensive search")
    start = sum(1 for _ in rows(PLAN))
    with ThreadPoolExecutor(C["workers"]) as pool:
        for i,r in enumerate(pool.map(exposure,archive[start:]),start):
            append(PLAN,[dict(r,event=i)])
    append(EVIDENCE,compare_evidence())
    counts = Counter(x["class"] for r in rows(EVIDENCE) for x in r["flags"])
    if [k for k,v in counts.most_common(2)]!=[TARGETS[n] for n in NAMES[:2]]:
        raise ValueError("targets do not match the two largest loss classes")
    print("classes",dict(counts),flush=True)


def controls():
    if SENTINELS.exists():
        return
    stream = control_run(CHAMP,True)
    old = one(OLD/"sentinels.jsonl")["stream"]
    # Prior champion and speed pack are identical except for names and timing.
    for g in old["games"]:
        if g["A"]!="v51" or g["B"]!="v51":
            raise ValueError("wrong reference")
        g["A"]=g["B"]=CHAMP
    checks = verify_controls(old,stream)
    append(SENTINELS,[dict(event=0,seed=P["aa_seed"],champion=CHAMP,stream=stream,checks=checks)])
    print("controls",checks,flush=True)


def schedule():
    rng = random.Random(F["split_seed"])
    held = set()
    budgets = R["probe_nodes"]
    for k in range(len(budgets)):
        group = range(k,F["training_deals"],len(budgets))
        held.update(rng.sample(group,round(len(group)*P["hold_percent"]/100)))
    return [(F["training_seed"]+i,budgets[i%len(budgets)],i in held) for i in range(F["training_deals"])]


def game(spec):
    seed,n,hold = spec
    row, = invoke("self",seed,n)
    return dict(row,seed=seed,hold=hold,champion=CHAMP,event=seed-F["training_seed"])


def fit(data):
    text = "".join(f"{g['deal']} {g['plies']} {int(g['hold'])} {moves_text(g['moves'])}\n" for g in data)
    model, = invoke("fit-outcome",stdin=text)
    return model


def weight_text(result):
    return " ".join(map(str,result["weights"]))+"\n"


def training(end):
    if FIT.exists():
        return
    saved = list(rows(TRAIN))
    specs = schedule()
    if any((r["deal"],r["nodes"],r["hold"])!=specs[i] or r["program"]!=metadata()["program"]
           for i,r in enumerate(saved)):
        raise ValueError("stale training set")
    for first in range(len(saved),len(specs),4*C["workers"]):
        if end-time.monotonic()<160:
            return
        chunk = specs[first:first+4*C["workers"]]
        with ThreadPoolExecutor(C["workers"]) as pool:
            for row in pool.map(game,chunk):
                append(TRAIN,[row])
        print("selfplay",first+len(chunk),flush=True)
    result = fit(rows(TRAIN))
    if not MODEL.exists():
        with MODEL.open("x",encoding="ascii",newline="\n") as file:
            file.write(weight_text(result))
    if MODEL.read_text()!=weight_text(result):
        raise ValueError("stale outcome weights")
    append(FIT,[dict(result,event=0,seed=F["split_seed"],champion=CHAMP,source=digest(TRAIN),model=digest(MODEL))])
    print("outcome fit",result["train"],result["held"],result["prior"],result["brier"],flush=True)


def admission():
    if digest(MODEL)!=one(FIT)["model"]:
        raise ValueError("changed weights")
    if not PANEL.exists():
        append(PANEL,rows(OLD/"bank.jsonl"))
    panel = list(rows(PANEL))
    if len(panel)!=200 or digest(PANEL)!=digest(OLD/"bank.jsonl"):
        raise ValueError("panel changed")
    if not BASE.exists():
        base = probe(panel,CHAMP,N)
        if match_exact(base,one(OLD/"pack.jsonl")["trial"]):
            raise ValueError("champion changed")
        append(BASE,[base])
    base = one(BASE)
    if any(base[k]!=metadata()[k] for k in ("program","config_hash","rules_hash","observation_hash")):
        raise ValueError("changed program")
    for i,name in enumerate(NAMES):
        if name in {r["name"] for r in rows(GATES)}:
            continue
        causal = triggers(list(rows(EVIDENCE)),name)
        if not causal["target_hits"]:
            raise ValueError("candidate never triggered on target")
        info = gate(name,panel,base)
        append(GATES,[dict(info,name=name,event=i,seed=R["panel_seed"],historical=causal,
                           source=digest(OUT/f"probe-{name}.jsonl"),model=digest(MODEL) if name=="G7" else None)])
        print(name,causal,info,flush=True)


def entrants():
    return [r["name"] for r in rows(GATES) if r["status"]=="enter"]


def block():
    end = guard()
    if (C["rules"]!="config/ruleset-selfplay-cw-v2.json" or not invoke("fixtures")[0]["ok"]
            or digest(OLD/"cycles.jsonl")!=one(START)["source"]):
        raise ValueError("preflight failed")
    complete_diagnosis()
    if end-time.monotonic()<170:
        return 3
    controls()
    if not all(r["passed"] for r in one(SENTINELS)["checks"].values()):
        from fourth_report import invalid
        invalid("sentinel")
        return 1
    training(end)
    if not FIT.exists() or end-time.monotonic()<170:
        return 3
    admission()
    for name in entrants():
        if name in done():
            continue
        seed = F["candidate_seed"]+NAMES.index(name)*P["seed_stride"]
        if end-time.monotonic()<150 or not Series(name,seed,CHAMP).run():
            return 3
    if end-time.monotonic()<130:
        return 3
    from fourth_report import finish
    finish()
    return 0


def launch():
    if SUMMARY.exists() or OUT!=MODEL.parent:
        raise ValueError("completed fourth cycle or wrong directory")
    if not DIAG.exists():
        raise ValueError("run archived flag diagnosis first")
    end = one(START)["start"]+R["cutoff_seconds"]
    while time.monotonic()<end-180:
        code = subprocess.call([sys.executable,"tests/forge/block.py",sys.executable,__file__,"measure"],
                               env=dict(os.environ,FG_END=str(end)))
        if code!=3 and time.monotonic()<end:
            return code
        if SUMMARY.exists():
            return code
    from fourth_report import invalid
    invalid("cutoff")
    return 1


if __name__=="__main__":
    if "FG_DEADLINE" not in os.environ:
        raise SystemExit("use forge.py fourth")
    sys.exit(block())

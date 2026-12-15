"""FGR0 replay keys go only to the referee. The sealed input is consumed in one batch."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
import statistics
import subprocess
import sys
import time

from build import EXE
from fifth_data import (C, CHAMP, F, N, NAMES, OLD, OUT, P, PANEL, PILOT, ROOT, S, digest,
                        fixtures, invoke, one, rows, save, stage, verdict)
from funnel import job, score
from library import moves_text
from round_gates import compare
from round_panel import encode, match_exact


def controls():
    if digest(PILOT/"pilot.jsonl")!=F["pilot_sha256"] or one(PILOT/"pilot.jsonl")["stage2"]!="drop":
        raise ValueError("pilot decision changed")
    fixtures()
    result = {}
    for label in ("aa","double"):
        start = time.monotonic()
        path = PILOT/f"whole-{label}.jsonl"
        frozen = one(PILOT/"whole.jsonl")[label]
        if digest(path)!=frozen["source"]:
            raise ValueError("sentinel source")
        original = [r for r in rows(path) if not r["surplus"]]
        aa = label=="aa"
        def run(row):
            games = invoke(*job("whole",aa,row["seed"]))
            for a,b in zip(games,row["games"],strict=True):
                if any(a[k]!=v for k,v in b.items() if k!="seconds"):
                    raise ValueError("champion trajectory changed")
            return score("whole",aa,row["seed"],games)
        with ThreadPoolExecutor(C["workers"]) as pool:
            scores = list(pool.map(run,original))
        v = verdict(scores)
        if (v["futile"] or v["decision"]!=int(not aa) or v["pairs"]!=len(scores)
                or (aa and set(scores)!={2}) or v["bins"]!=frozen["bins"]):
            raise ValueError("stage 3 sentinel failed")
        result[label] = dict(v,source=digest(path),seconds=time.monotonic()-start,scores=scores)
    return dict(seed=original[0]["seed"],checks=result)


def ceiling():
    stage("controls")
    tests = {}
    for name,count in zip(NAMES,F["opportunities"],strict=True):
        start = time.perf_counter()
        bound = count*F["gain_elo"]/F["defendable"]
        tests[name] = dict(elo=bound,enter=bound>=C["S"]["elo1"],seconds=time.perf_counter()-start)
    return dict(seed=F["screen_seed"],tests=tests)


def read_suite(label):
    if label not in ("dev","sealed"):
        raise ValueError("invalid suite")
    if label=="sealed":
        stage("confirm")
        # Leave the marker even on failure. Audit and subsequent cycles never open the test set.
        marker = OUT/"sealed-open.jsonl"
        marker.touch(exist_ok=False)
        save(marker,event=0,seed=S["split_seed"],source=F["sealed_sha256"],freeze=digest(OUT/"confirm.jsonl"))
    raw = (ROOT/f"data/derived/fgr0/{label}.jsonl").read_bytes()
    if sha256(raw).hexdigest()!=F[label+"_sha256"]:
        raise ValueError("puzzle fingerprint")
    data = [json.loads(line) for line in raw.splitlines()]
    if len(data)!=(35 if label=="dev" else 30) or any(r["deeper"]!=1 or r["status"]!="proved" for r in data):
        raise ValueError("unverified puzzle")
    return [{k:r[k] for k in ("seed","game","team","ply","capture","hash","event")} for r in data]


def referee_input():
    # study.games() checks the archived observation, rules, layouts and all source game indices.
    sys.path.insert(0,str(ROOT/"tests/fgr0"))
    import study
    archive = study.games()
    for x in json.load(sys.stdin):
        _,game,team = archive[x["game"]]
        if (game["deal"],team)!=(x["seed"],x["team"]):
            raise ValueError("wrong FGR0 game")
        moves = [t["decision"]["move"] for t in game["turns"]]
        print(x["seed"],x["ply"],moves_text(moves[:x["ply"]]),x["capture"],moves[x["capture"]][1],x["hash"])


def puzzles(items,names,exe=EXE):
    process = subprocess.run([sys.executable,__file__,"input"],input=json.dumps(items),
                             env=dict(os.environ,FG_RUN="rv2-hour4"),text=True,capture_output=True,
                             timeout=max(1,float(os.environ["FG_DEADLINE"])-time.monotonic()))
    if process.returncode:
        raise ValueError("FGR0 archive mapping failed")
    lines = process.stdout.splitlines()
    if len(lines)!=len(items):
        raise ValueError("puzzle count")
    def evaluate(line):
        result, = invoke("puzzles",*names,stdin=line+"\n",exe=exe)
        return result
    with ThreadPoolExecutor(C["workers"]) as pool:
        results = list(pool.map(evaluate,lines))
    for p,r in zip(items,results,strict=True):
        if any(r[k]!=p[k] for k in ("seed","ply","hash")) or [t["name"] for t in r["trials"]]!=names:
            raise ValueError("puzzle order")
    return results


def phase(ply):
    return sum(ply>=v for v in P["phase_ends"])


def victories(dev):
    # Only 20k winners from the pilot, prior to any cycle-five choice. No reused root.
    pool = []
    for label in ("aa","double"):
        for r in rows(PILOT/f"whole-{label}.jsonl"):
            if r["surplus"]:
                continue
            for g in r["games"]:
                if g["a_score"]!=1 or g["nodes_a"]!=N or g["A"]!=CHAMP:
                    continue
                for t in g["turns"]:
                    if t["decision"]["seat"]%2==g["a_team"]:
                        pool.append((g,t["ply"]))
    result,used = [],Counter()
    for x in dev:
        candidates = [i for i,(_,p) in enumerate(pool) if phase(p)==phase(x["ply"])]
        i = min(candidates,key=lambda i:(used[pool[i][0]["deal"]],abs(pool[i][1]-x["ply"]),i))
        g,p = pool.pop(i)
        used[g["deal"]]+=1
        result.append(dict(deal=g["deal"],ply=p,prefix=[t["decision"]["move"] for t in g["turns"][:p]],
                           actual=g["turns"][p]["decision"]["move"]))
    return result


def bench(name,items):
    results = invoke("bench",name,N,0,stdin=encode(items))
    for p,r in zip(items,results,strict=True):
        if (p["deal"],p["ply"])!=(r["deal"],r["ply"]) or not 0<r["nodes"]<=N:
            raise ValueError("root or node budget")
    total = sum(r["nodes"] for r in results)
    elapsed = sum(r["seconds"] for r in results)
    return dict(results=results,count=len(items),nodes=total,nps=total/elapsed,seconds=elapsed,
                hits=sum(r["move"]==p.get("best") for r,p in zip(results,items)),
                depth=statistics.fmean(r["depth"] for r in results))


def counts(trials,i):
    tests = [r["trials"][i] for r in trials]
    values = [t["pass"] for t in tests]
    return dict(solved=values.count(1),failed=values.count(-1),unknown=values.count(0),
                triggered=sum(t["triggers"]>0 for t in tests),replaced=sum(t["replacements"] for t in tests),
                changed=sum(t["move"]!=r["trials"][0]["move"] for t,r in zip(tests,trials)))


def admission(name,measurement,dev,base):
    if not measurement["changed"]:
        return "no-change"
    if name=="Bomb" and not measurement["replaced"]+dev["replaced"]:
        return "no-survival-gain"
    if measurement["ratio"]<C["round2"]["speed_floor_percent"]/100:
        return "slow"
    return "dev-regression" if dev["solved"]<base["solved"] else "enter"


def panel():
    selected = [name for name in NAMES if stage("ceiling")["tests"][name]["enter"]]
    if digest(PANEL)!=F["bank_sha256"]:
        raise ValueError("bank fingerprint")
    bank,dev = list(rows(PANEL)),read_suite("dev")
    if len(bank)!=200 or len({r["position"] for r in bank})!=200:
        raise ValueError("bank count")
    won = victories(dev)
    names = [CHAMP,*selected]
    wins,probes,times = {},{},{}
    for name in names:
        start = time.monotonic()
        wins[name] = bench(name,won)
        if name==CHAMP and any(r["move"]!=p["actual"] for r,p in zip(wins[name]["results"],won)):
            raise ValueError("won root changed")
        times[name] = time.monotonic()-start
    for name in names:
        start = time.monotonic()
        probes[name] = bench(name,bank)
        times[name] += time.monotonic()-start
        if name==CHAMP and match_exact(probes[name],one(OLD/"champion.jsonl")):
            raise ValueError("changed champion")
    start = time.monotonic()
    trials = puzzles(dev,names)
    shared = time.monotonic()-start
    gates = {}
    for i,name in enumerate(names):
        t = compare(probes[name],probes[CHAMP])
        t.update(replaced=sum(r["comparisons"] for r in probes[name]["results"]),
                 triggered=sum(r["triggers"]>0 for r in probes[name]["results"]))
        w = wins[name]["results"]
        score = counts(trials,i)
        gates[name] = dict(panel=t,dev=score,won_changed=sum(r["move"]!=p["actual"] for r,p in zip(w,won)),
                           won_triggered=sum(r["triggers"]>0 for r in w),seconds=times[name]+shared,
                           status="base" if not i else admission(name,t,score,counts(trials,0)))
    print("admission",[(n,r["status"],r["panel"]["changed"],r["dev"]["solved"]) for n,r in gates.items()],flush=True)
    return dict(seed=C["round2"]["panel_seed"],gates=gates,probes=probes,wins=wins,trials=trials,
                shared=shared,phases=[phase(x["ply"]) for x in dev],names=names)


if __name__=="__main__" and sys.argv[1:]==["input"]:
    referee_input()

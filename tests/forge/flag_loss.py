"""Recover every distinct loss by a 20k champion in the three frozen V2 cycles."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import os
import time
from records import HOME, C, OUT, append, rows, digest, metadata, invoke
from library import moves_text
from round_panel import START

F = C["round4"]
OLD = HOME/F["previous"]
STRICT = OUT/"flags.jsonl"
DIAG = OUT/"opportunities.jsonl"
CLASSES = ("direct","team","engineer","bomb","rail","other")
CHAMPIONS = ("v5rt","v51","v51pack")


def archived():
    for cycle in (1,2,3):
        path = HOME/f"rv2-hour{cycle}"
        if cycle==1:
            index = list(rows(path/"batches.jsonl"))
            ends = {(b["name"],b["stage"]):b["pairs"] for b in index}
            first = {}
            for b in index:
                key = b["name"],b["stage"]
                start = first.setdefault(key,b["seed"])
                for pair in rows(path/f"batch-{b['event']:03d}.jsonl"):
                    if pair["seed"]<start+ends[key]:
                        yield cycle,pair,pair["games"]
        else:
            for r in rows(path/"screens.jsonl"):
                source = path/f"matches-{r['name']}-{r['stage']}.jsonl"
                if digest(source)!=r["source"]:
                    raise ValueError("archive changed")
                for pair in rows(source):
                    yield cycle,pair,pair["games"]
            sentinel, = rows(path/"sentinels.jsonl")
            yield cycle,sentinel,sentinel["stream"]["games"]
            for g in rows(path/"selfplay.jsonl"):
                yield cycle,g,[g]


def losses():
    seen = {}
    for cycle,entry,games in archived():
        if any(entry[k]!=metadata()[k] for k in ("rules_hash","observation_hash","layout_hash")):
            raise ValueError("wrong archive rules")
        for g in games:
            if g["a_score"]==.5:
                continue
            side = "A" if g["a_score"]==0 else "B"
            if g[side] not in CHAMPIONS or g["nodes_"+side.lower()]!=C["nodes"]:
                continue
            loser = g["a_team"] if side=="A" else 1-g["a_team"]
            key = g["deal"],loser
            trace = moves_text(t["decision"]["move"] for t in g["turns"])
            if key in seen:
                if seen[key]!=trace:
                    raise ValueError("same deal and losing team have distinct trajectories")
                continue
            seen[key]=trace
            yield cycle,g,loser


def replay(item):
    cycle,g,loser = item
    return f"{g['deal']} {g['plies']} {loser} "+moves_text(t["decision"]["move"] for t in g["turns"])+"\n"


def flagged(g,loser):
    return [t["ply"] for t in g["turns"] if t["hindsight"]["tag"] in ("flag_taken","bomb_flag")
            and t["decision"]["seat"]%2!=loser]


def analyze(item, mode="save"):
    cycle,g,loser = item
    result, = invoke(mode,stdin=replay(item))
    if (result["result"]!=g["result"] or result["seed"]!=g["deal"]
            or [f["capture"] for f in result["flags"]]!=flagged(g,loser)):
        raise ValueError("changed capture sequence")
    return dict(result,cycle=cycle,loser=loser,a_team=g["a_team"],opponent=g["A"] if g["a_score"] else g["B"])


def table(data):
    groups = defaultdict(list)
    for r in data:
        for f in r["flags"]:
            groups[f["class"]].append((r,f))
    result = {}
    for name in CLASSES:
        subset = groups[name]
        hits = [(r,f) for r,f in subset if f["first"]>=0]
        examples = sorted(subset,key=lambda p:(p[1]["first"]<0,p[1]["earlier_unknown"],p[0]["seed"]))
        hist = Counter(f["capture"]-f["first"] for _,f in hits)
        result[name] = dict(events=len(subset),games=len({r["event"] for r,f in subset}),found=len(hits),
                            uncertain_first=sum(f["earlier_unknown"]>0 for _,f in hits),
                            unknown=sum(f["unknown"]>0 and f["first"]<0 for _,f in subset),
                            distribution={str(k):v for k,v in sorted(hist.items())},
                            examples=[f"{r['seed']}/A{r['a_team']}/{f['first']}/{f['capture']}" for r,f in examples[:3]])
    return result


def diagnose():
    if OUT.name!="rv2-hour4" or not invoke("fixtures")[0]["ok"]:
        raise ValueError("bad fourth cycle")
    if not START.exists():
        append(START,[dict(event=0,seed=F["training_seed"],start=time.monotonic(),utc=time.time(),
                           source=digest(OLD/"cycles.jsonl"))])
    previous, = rows(OLD/"cycles.jsonl")
    if previous["champion"]!="v51pack" or previous["cycle_verdict"]!="empty":
        raise ValueError("wrong champion")
    items = list(losses())
    count = sum(len(flagged(g,loser)) for _,g,loser in items)
    print("archives",len(items),count,flush=True)
    if count<40:
        raise ValueError("insufficient archived flag losses")
    for mode,path in [("flags",STRICT),("save",DIAG)]:
        if not path.exists() or sum(1 for _ in rows(path))<len(items):
            run_pass(items,mode,path)
    print(table(rows(DIAG)),flush=True)


def run_pass(items,mode,path):
    saved = list(rows(path))
    if any(r["seed"]!=items[i][1]["deal"] or r["program"]!=metadata()["program"] for i,r in enumerate(saved)):
        raise ValueError("changed loss inputs")
    with ThreadPoolExecutor(C["workers"]) as pool:
        for i,item in enumerate(pool.map(lambda item:analyze(item,mode),items[len(saved):]),len(saved)):
            append(path,[dict(item,event=i)])
            if (i+1)%100==0:
                print("losses",i+1,"elapsed",round(time.monotonic()-next(rows(START))["start"]),flush=True)


if __name__=="__main__":
    if "FG_DEADLINE" not in os.environ:
        raise SystemExit("use block.py")
    diagnose()

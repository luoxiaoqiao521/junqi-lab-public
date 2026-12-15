"""Deal-ordered racing and a frozen independent 150-deal-per-cycle confirmation."""
from collections import Counter
import time

from fifth_data import CHAMP, F, N, NAMES, OUT, P, S, check, digest, rows, save, stage, verdict
from fifth_panel import counts, puzzles, read_suite
from measure import bins, elo
from stream import feed


def status(v,cap):
    if v["decision"]:
        return "H1" if v["decision"]>0 else "H0"
    if v["futile"]:
        return "futile"
    return "cap" if v["pairs"]==cap else "live"


def play(name,series,target,path,bundle=False):
    start = time.monotonic()
    scores = series["scores"]
    offset = len(scores)
    first = series["seed"]+offset
    pending = {}
    used = 0

    def stopped():
        return series["status"]!="live"

    def receive(args,games,busy):
        nonlocal used
        pending[args[1]] = games,busy
        while first+used in pending:
            seed = first+used
            pair,elapsed = pending.pop(seed)
            value, = bins(pair)
            extra = stopped()
            if not extra:
                scores.append(value)
                if not bundle:
                    v = verdict(scores)
                    series.update(status=status(v,P["cap"]),test=v)
            save(path,event=offset+used,seed=seed,games=pair,busy=elapsed,bin=value,surplus=extra)
            used += 1

    jobs = (("pair",series["seed"]+i,name,CHAMP,N,N) for i in range(offset,target))
    feed(jobs,receive,stopped)
    if pending:
        raise ValueError("non-contiguous race")
    if len(scores)<target and not stopped():
        series["status"] = "time"
    series["seconds"] += time.monotonic()-start
    series.update(surplus=used-len(scores)+offset,elo=elo(scores) if scores else None)
    print(name,len(scores),series["status"],round(series["seconds"],2),flush=True)


def eliminate(active,series,gates):
    def key(name):
        scores = series[name]["scores"]
        return -sum(scores)/len(scores),-gates[name]["dev"]["solved"],NAMES.index(name)
    ranked = sorted((n for n in active if series[n]["status"]=="live"),key=key)
    keep = (len(ranked)+1)//2
    for name in ranked[keep:]:
        series[name]["status"] = "race"
    return ranked[:keep]


def bundle_members(series):
    return [name for name in NAMES if name in series and
            (series[name]["status"]=="H1" or
             (len(series[name]["scores"])>=F["race_first"] and
              sum(series[name]["scores"])>2*len(series[name]["scores"])))]


def outcomes(path):
    tally = Counter("truncated" if g["result"]==4 else {0:"loss",.5:"draw",1:"win"}[g["a_score"]]
                    for r in rows(path) if not r["surplus"] for g in r["games"])
    return {k:tally[k] for k in ("win","draw","loss","truncated")}


def screen():
    gates = stage("panel")["gates"]
    active = [n for n in NAMES if n in gates and gates[n]["status"]=="enter"]
    series = {n:dict(seed=F["screen_seed"]+NAMES.index(n)*P["seed_stride"],scores=[],seconds=0,
                     status="live",test=None) for n in active}
    history = []
    if any((OUT/f"race-{n}.jsonl").exists() for n in NAMES):
        raise ValueError("existing race evidence")
    target = F["race_first"]
    while active:
        for n in active:
            play(n,series[n],target,OUT/f"race-{n}.jsonl")
        keep = eliminate(active,series,gates)
        history.append(dict(target=target,entered=active,keep=keep,
                            statuses={n:series[n]["status"] for n in active}))
        active = keep
        target = min(target*2,P["cap"])
    for name,r in series.items():
        path = OUT/f"race-{name}.jsonl"
        r.update(source=digest(path) if path.exists() else None,outcomes=outcomes(path))
    return dict(seed=F["screen_seed"],series=series,rounds=history,members=bundle_members(series),
                panel=digest(OUT/"panel.jsonl"))


def confirm(previous=None):
    frozen = stage("screen")
    members = frozen["members"]
    cycle = 1 if previous is None else previous["cycle"]+1
    stride = S["per_cycle"]
    seed = F["bundle_seed"]+(cycle-1)*stride
    source = digest(OUT/"screen.jsonl")
    prior = []
    if previous is not None:
        check(previous)
        prior = previous["scores"]
        if (previous["screen"]!=source or previous["members"]!=members or not members
                or cycle>S["cycles"] or len(prior)!=(cycle-1)*stride or previous["status"]!="live"
                or verdict(prior,True)!=previous["test"]
                or previous["source"]!=digest(OUT/f"bundle-{cycle-1}.jsonl")):
            raise ValueError("cannot change or restart a frozen bundle")
    if not members:
        return dict(seed=seed,cycle=cycle,screen=source,members=[],scores=[],status="skip")
    name = "+".join(members)
    path = OUT/f"bundle-{cycle}.jsonl"
    if path.exists():
        raise ValueError("confirmation cycle already used")
    batch = dict(seed=seed,status="live",scores=[],seconds=0)
    play(name,batch,stride,path,True)
    scores = prior+batch["scores"]
    test = verdict(scores,True) if len(scores)==cycle*stride else None
    return dict(seed=seed,cycle=cycle,screen=source,members=members,scores=scores,test=test,
                status=status(test,stride*S["cycles"]) if test else "time",
                source=digest(path) if path.exists() else None,elo=elo(scores) if scores else None,
                outcomes=outcomes(path))


def carry():
    # A later expressly dispatched cycle can continue this exact bundle, never reselect it.
    stage("sealed")
    previous = stage("confirm")
    source = OUT/"confirm.jsonl"
    while (OUT/f"carry-{previous['cycle']+1}.jsonl").exists():
        name = f"carry-{previous['cycle']+1}"
        next_cycle = stage(name)
        if (next_cycle["previous"]!=digest(source) or next_cycle["cycle"]!=previous["cycle"]+1
                or next_cycle["scores"][:len(previous["scores"])]!=previous["scores"]
                or previous["source"]!=digest(OUT/f"bundle-{previous['cycle']}.jsonl")):
            raise ValueError("changed confirmation chain")
        previous,source = next_cycle,OUT/(name+".jsonl")
    from fifth_data import run_stage
    run_stage(f"carry-{previous['cycle']+1}",lambda:dict(confirm(previous),previous=digest(source)))


def sealed():
    bundle = stage("confirm")
    names = [CHAMP,*NAMES]
    if len(bundle["members"])>1:
        names.append("+".join(bundle["members"]))
    if any(r["stage"]=="sealed" for r in rows(OUT/"stages.jsonl")):
        raise ValueError("sealed stage already measured")
    suite = read_suite("sealed")
    data = puzzles(suite,names)
    # Only the aggregate leaves this function. Do not retain any sealed key, label or choice.
    results = {n:counts(data,i) for i,n in enumerate(names)}
    for i,name in enumerate(names):
        results[name]["transitions"] = dict(Counter(
            f'{r["trials"][0]["pass"]}->{r["trials"][i]["pass"]}' for r in data))
    return dict(seed=S["split_seed"],suite=F["sealed_sha256"],results=results,
                freeze=digest(OUT/"confirm.jsonl"))

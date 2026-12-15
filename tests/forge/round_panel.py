"""Second cycle preflight. V1 supplies replay prefixes only. All decisions and reference lines are V2."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import random
import statistics
import subprocess
import time
from library import moves_text
from records import C, HOME, OUT, append, digest, invoke, rows

R = C["round2"]
START = OUT / "start.jsonl"
PANEL = OUT / "bank.jsonl"
PROFILE = OUT / "profile.jsonl"
B3 = OUT / "b3.jsonl"
BEFORE = HOME / R["previous"]
CLOSE = OUT / "g2.jsonl"


def encode(panel, played=False):
    return "".join(f"{p['deal']} {p['ply']} {moves_text(p['prefix'])} " +
                   (moves_text([p["played"]]) if played else "") + "\n" for p in panel)


def shards(panel, action):
    width = C["workers"]
    parts = [panel[i::width] for i in range(width)]
    ordered = [None]*len(panel)
    with ThreadPoolExecutor(width) as pool:
        for i, group in enumerate(pool.map(action, parts)):
            if len(group)!=len(parts[i]):
                raise ValueError("partial shard")
            ordered[i::width] = group
    return ordered


def reconstruct():
    source = HOME / "problems.jsonl"
    data = list(rows(source))
    if any(p["layout_hash"] != C["layout_sha256"] for p in data):
        raise ValueError("layout fingerprint changed")
    random.Random(R["panel_seed"]).shuffle(data)
    chosen = {}
    for first in range(0,len(data),R["roots"]):
        chunk = data[first:first+R["roots"]]
        rebuilt = shards(chunk, lambda group: invoke("bank", stdin=encode(group, True)))
        for p, f in zip(chunk,rebuilt,strict=True):
            if (p["ply"],p["played"],p["a_team"]) != (f["ply"],f["played"],f["team"]):
                raise ValueError("invalid V2 prefix")
            if f["strict"]:
                chosen.setdefault(f["position"], dict(f, seed=p["deal"], deal=p["deal"], prefix=p["prefix"],
                                  first=p["first"], layouts=p["layouts"], source=digest(source)))
            if len(chosen)==R["roots"]:
                append(PANEL,[dict(item,event=i) for i,item in enumerate(chosen.values())])
                return
    raise ValueError("not enough distinct V2 problems")


def probe(panel, name, nodes, mode=0):
    start = time.monotonic()
    def run(group):
        return invoke("bench", name, nodes, mode, stdin=encode(group))
    data = shards(panel,run) if name=="v3" else run(panel)
    for p,r in zip(panel,data,strict=True):
        if (r["deal"],r["ply"]) != (p["deal"],p["ply"]):
            raise ValueError("benchmark order")
    total, seconds = sum(r["nodes"] for r in data), sum(r["seconds"] for r in data)
    return dict(name=name, budget=nodes, event=0, seed=R["panel_seed"], panel=digest(PANEL), count=len(panel),
                hits=sum(r["move"]==p["best"] for p,r in zip(panel,data)), depth=statistics.fmean(r["depth"] for r in data),
                nps=total/seconds, nodes=total, seconds=seconds, wall=time.monotonic()-start, results=data)


def profile(panel, champion="v51"):
    sample = panel[:R["profile_roots"]]
    report = probe(sample,champion,C["nodes"],3)
    totals = {name:sum(r["profile"][name][0] for r in report["results"]) for name in report["results"][0]["profile"]}
    hot = sorted(totals,key=totals.get,reverse=True)
    shares = {k:totals[k]/report["seconds"] for k in hot}
    append(PROFILE,[dict(report, shares=shares, hot=hot[:3])])
    print("profile",shares,flush=True)


def match_exact(ref, trial):
    for i,(a,b) in enumerate(zip(ref["results"],trial["results"],strict=True)):
        for key in ("deal","ply","nodes","depth","move","root"):
            if a[key]!=b[key]:
                return dict(index=i,field=key)
    return None


def equivalence(panel, name, ref):
    # Native mode 2 fails on the first unequal leaf. No timing includes the audit pass.
    try:
        audit = probe(panel,name,C["nodes"],2)
    except RuntimeError as exc:
        if "acceleration changed" not in str(exc):
            raise
        return dict(passed=False, mismatch="leaf", checked=0)
    mismatch = match_exact(ref,audit)
    if mismatch:
        return dict(passed=False, mismatch=mismatch, checked=mismatch["index"])
    trial = probe(panel,name,C["nodes"])
    mismatch = match_exact(ref,trial)
    checked = sum(r["comparisons"] for r in audit["results"])
    if not checked:
        raise ValueError("missing equality comparison")
    return dict(passed=mismatch is None,mismatch=mismatch,checked=checked,trial=trial,
                ratio=trial["nps"]/ref["nps"],audit=audit["results"])


def check_scale(panel):
    original = os.environ["FG_DEADLINE"]
    os.environ["FG_DEADLINE"] = str(min(float(original)-8,time.monotonic()+R["b3_seconds"]-3))
    runs = []
    try:
        for name,n in [("v5rt",v) for v in R["probe_nodes"]]+[("v4",C["nodes"]),("v3",1000)]:
            r = probe(panel,name,n)
            runs.append(dict(r,event=len(runs)))
            print("B3",name,n,r["hits"],round(r["wall"],1),flush=True)
    finally:
        os.environ["FG_DEADLINE"] = original
    hits = [r["hits"] for r in runs[:4]]
    ordered = all(a<b for a,b in zip(hits,hits[1:]))
    append(B3, [dict(event=0,seed=R["panel_seed"],series=runs,monotone=ordered,wall=sum(r["wall"] for r in runs))])
    return next(r for r in runs if r["name"]=="v5rt" and r["budget"]==C["nodes"])


def pilot():
    OUT.mkdir(parents=True,exist_ok=True)
    with START.open("x",encoding="utf8") as f:
        f.write(json.dumps(dict(start=time.monotonic(),utc=time.time()))+"\n")
    if C["rules"]!="config/ruleset-selfplay-cw-v2.json" or not invoke("fixtures")[0]["ok"]:
        raise ValueError("bad V2 control")
    prior, = rows(BEFORE/"cycles.jsonl")
    if prior["cycle_verdict"]!="productive" or prior["source"]!=digest(BEFORE/"results.jsonl"):
        raise ValueError("cycle one not accepted")
    reconstruct()
    panel = list(rows(PANEL))
    print("rejudged", len(panel),digest(PANEL),flush=True)
    profile(panel)
    ref = check_scale(panel)
    test = equivalence(panel,"G2",ref)
    append(CLOSE,[dict(test,event=0,seed=R["panel_seed"],source=prior["source"],prior=digest(BEFORE/"cycles.jsonl"))])
    print("G2",test["passed"],test.get("checked"),test.get("ratio"),flush=True)


if __name__=="__main__":
    if "FG_DEADLINE" not in os.environ:
        raise SystemExit("run under block.py")
    pilot()

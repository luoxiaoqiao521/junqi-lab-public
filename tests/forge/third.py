"""One bounded V2 decision cycle. No champion changes before the primary C test closes."""
from concurrent.futures import ThreadPoolExecutor
import os
import random
import subprocess
import sys
import time
from ladder import clock_nodes
from library import moves_text
from measure import bins, sequential, elo
from records import C, OUT, HOME, ROOT, append, rows, digest, invoke, metadata
from round_gates import gate, GATES
from round_panel import R, PANEL, PROFILE, START, BEFORE, profile, probe, equivalence, match_exact
from stream import P, Series, SENTINELS, TRIALS, control_run, verify_controls, guard, feed

T = C["round3"]
OLD = HOME/T["previous"]
N = C["nodes"]
REFERENCE = OUT/"v51.jsonl"
PROBE = OUT/"g6.jsonl"
PACK = OUT/"pack.jsonl"
LOW = OUT/"lower.jsonl"
UPPER = OUT/"upper.jsonl"
TRAIN = OUT/"selfplay.jsonl"
FIT = OUT/"policy.jsonl"
MODEL = ROOT/T["model"]
SUMMARY = OUT/"cycles.jsonl"


def one(path):
    item, = rows(path)
    return item


def done():
    return {item["name"]:item for item in rows(TRIALS)}


def validate():
    prior = one(OLD/"cycles.jsonl")
    queue = one(OLD/"confirmation.jsonl")
    if (prior["champion"]!="v51" or prior["cycle_verdict"]!="productive" or queue["name"]!="G6"
            or queue["champion"]!="v51" or queue["source"]!=digest(OLD/"cycles.jsonl")
            or queue["next_seed"]!=T["confirm_seed"] or queue["scores"] or queue["llr"] or queue["pairs"]
            or queue["stage"]!="C" or prior["panel"]!=digest(OLD/"bank.jsonl")):
        raise ValueError("wrong confirmation or panel")
    if (OUT!=MODEL.parent or C["rules"]!="config/ruleset-selfplay-cw-v2.json" or N!=20000 or R["slots"]!=6
            or T["confirm_cap"]!=300 or P["cap"]!=150 or C["v5"]["lmr"] or not invoke("fixtures")[0]["ok"]):
        raise ValueError("wrong third-cycle configuration")
    seeds = sorted(v for k,v in T.items() if k.endswith("_seed") and k!="split_seed")
    if any(b-a<C["S"]["cap"]+C["C"]["cap"] for a,b in zip(seeds,seeds[1:])):
        raise ValueError("overlapping seeds")
    return prior


def setup():
    prior = validate()
    if not START.exists():
        append(START,[dict(start=time.monotonic(),utc=time.time(),seed=T["confirm_seed"],event=0,
                           source=digest(OLD/"confirmation.jsonl"))])
    start = one(START)
    if any(start[k]!=metadata()[k] for k in ("program","config_hash","rules_hash","layout_hash","observation_hash")):
        raise ValueError("changed cycle inputs")
    if not PANEL.exists():
        panel = list(rows(OLD/"bank.jsonl"))
        if len(panel)!=R["roots"] or any(prior[k]!=metadata()[k] for k in ("rules_hash","layout_hash","observation_hash")):
            raise ValueError("incompatible prior panel")
        # Preserve original provenance. Only the prefix is used for throughput and equivalence.
        append(PANEL,panel)
        if digest(PANEL)!=prior["panel"]:
            raise ValueError("panel changed")
    if not SENTINELS.exists():
        stream = control_run("v51",True)
        checks = verify_controls(one(OLD/"sentinels.jsonl")["stream"],stream)
        append(SENTINELS,[dict(event=0,seed=P["aa_seed"],champion="v51",stream=stream,checks=checks)])
        print("sentinels",checks,flush=True)
    if not all(item["passed"] for item in one(SENTINELS)["checks"].values()):
        from third_report import invalid
        invalid("failed sentinel")
        raise ValueError("failed sentinel")
    panel = list(rows(PANEL))
    for path,name,old in [(REFERENCE,"v51",OLD/"champion.jsonl"),(PROBE,"G6",OLD/"probe-G6.jsonl")]:
        if not path.exists():
            measured = probe(panel,name,N)
            if match_exact(one(old),measured) is not None:
                raise ValueError("changed C entrant")
            append(path,[measured])
            print(name,"nps",round(measured["nps"]),flush=True)


def timed_nodes():
    return clock_nodes(N,one(PROBE)["nps"],one(REFERENCE)["nps"])


def parent():
    return "v52" if done()["G6"]["decision"]==1 else "v51"


def champion():
    return parent()+("pack" if one(PACK)["promote"] else "")


def reference():
    return one(PROBE if parent()=="v52" else REFERENCE)


def current():
    record = one(PACK)
    return record["trial"] if record["promote"] else reference()


def pack():
    panel = list(rows(PANEL))
    if not PACK.exists():
        result = equivalence(panel,parent()+"pack",reference())
        promoted = result["passed"] and result["ratio"]>1
        append(PACK,[dict(result,seed=R["panel_seed"],event=0,parent=parent(),promote=promoted)])
        print("pack",parent(),promoted,result.get("ratio"),result["checked"],flush=True)
    if not PROFILE.exists():
        profile(panel,champion())


def lower():
    if LOW.exists():
        return
    if parent()=="v51":
        record = one(SENTINELS)
        append(LOW,[dict(record["checks"]["known"],seed=P["known_seed"],event=0,source=digest(SENTINELS),
                         count=P["known_pairs"],champion=champion())])
        return
    first,n = T["lower_seed"],P["known_pairs"]
    jobs = [("pair",d,champion(),champion(),N,N//2) for d in range(first,first+n)]
    games = []
    feed(jobs,lambda job,pair,seconds:games.extend(pair),lambda:False)
    scores = bins(games)
    if len(scores)!=n:
        raise ValueError("incomplete lower segment")
    append(LOW,[dict(sequential("S",scores),seed=first,event=0,champion=champion(),games=games,
                     count=n,score=sum(scores)/(4*n),elo=elo(scores))])


def upper_prefix():
    if parent()=="v52":
        return [],T["double_seed"],None
    # V5, V5.1 and its audited pack have the same fixed-node semantics. Use only complete pairs.
    index = BEFORE/"batches.jsonl"
    batches = [r for r in rows(index) if r["name"]=="double"]
    prior = batches[-1]
    scores = prior["scores"]
    replay = sequential("S",scores)
    first = P["double_seed"]+len(scores)
    games = [g for b in batches for p in rows(BEFORE/f"batch-{b['event']:03d}.jsonl")
             if p["seed"]<first for g in p["games"]]
    # The first archive used 15 significant digits. Only the serialized LLR is rounded.
    if (prior["decision"] or prior["nodes"]!=[2*N,N] or prior["pairs"]!=len(scores)
            or any(prior[k]!=metadata()[k] for k in ("rules_hash","layout_hash","observation_hash"))
            or bins(games)!=scores or games[0]["deal"]!=P["double_seed"] or replay["decision"]
            or replay["bins"]!=prior["bins"] or abs(replay["llr"]-prior["llr"])>1e-12):
        raise ValueError("changed doubling prefix")
    return scores,first,digest(index)


def doubling():
    if not UPPER.exists():
        scores,first,source = upper_prefix()
        append(UPPER,[dict(seed=first,event=0,scores=scores,source=source,champion=champion())])
    prefix = one(UPPER)
    return Series("double",prefix["seed"],champion(),prior=prefix["scores"],budget=(2*N,N),player=champion()).run()


def split():
    deals = range(T["training_seed"],T["training_seed"]+T["training_deals"])
    count = round(len(deals)*P["hold_percent"]/100)
    return set(random.Random(T["split_seed"]).sample(deals,count))


def fit(games):
    lines = []
    for g in games:
        moves = moves_text(t["decision"]["move"] for t in g["turns"])
        lines.append(f"{g['deal']} {g['plies']} {int(g['hold'])} {moves}\n")
    model, = invoke("fit-policy",stdin="".join(lines))
    return model


def weights(model):
    return champion()+" "+" ".join(map(str,model["weights"]))+"\n"


def train():
    held = split()
    prior = list(rows(TRAIN))
    first = T["training_seed"]
    if any(g["event"]!=i or g["deal"]!=first+i or g["hold"]!=(first+i in held) for i,g in enumerate(prior)):
        raise ValueError("bad training prefix")
    def game(d):
        result, = invoke("play",d,0,champion(),champion(),N,N)
        return dict(result,seed=d,event=d-first,hold=d in held)
    # With identical deterministic players the swapped game would duplicate every position.
    with ThreadPoolExecutor(C["workers"]) as pool:
        for row in pool.map(game,range(first+len(prior),first+T["training_deals"])):
            append(TRAIN,[row])
    if not FIT.exists():
        result = fit(rows(TRAIN))
        if not MODEL.exists():
            with MODEL.open("x",encoding="ascii",newline="\n") as f:
                f.write(weights(result))
        if MODEL.read_text()!=weights(result):
            raise ValueError("policy changed")
        append(FIT,[dict(result,seed=T["split_seed"],event=0,champion=champion(),held_deals=sorted(held),
                         source=digest(TRAIN),model=digest(MODEL))])
        print("G9",result["train"],result["held"],"held top-k",result["top_hits"],flush=True)
    if one(FIT)["model"]!=digest(MODEL):
        raise ValueError("changed model")
    if not GATES.exists():
        report = gate("G9",list(rows(PANEL)),current())
        append(GATES,[dict(report,name="G9",event=0,seed=R["panel_seed"],model=digest(MODEL),source=digest(OUT/"probe-G9.jsonl"))])
        print("G9 gate",report,flush=True)


def block():
    setup()
    end = guard()
    for name in ("G6","G6-time","pack","lower","double","policy","G9","report"):
        if name in done():
            continue
        if end-time.monotonic()<170:
            return 3
        if name=="G6":
            if not Series(name,T["confirm_seed"],stage="C",cap=T["confirm_cap"]).run():
                return 3
        elif name=="G6-time":
            if not Series(name,T["timed_seed"],player="G6",budget=(timed_nodes(),N)).run():
                return 3
        elif name=="pack":
            pack()
        elif name=="lower":
            lower()
        elif name=="double":
            if not doubling():
                return 3
        elif name=="policy":
            train()
        elif name=="G9" and one(GATES)["status"]=="enter":
            if not Series(name,T["policy_seed"],champion()).run():
                return 3
        elif name=="report":
            from third_report import finish
            finish()
    return 0


def launch():
    if SUMMARY.exists() or OUT!=MODEL.parent:
        raise ValueError("third cycle already recorded or wrong output directory")
    while True:
        env = dict(os.environ)
        if START.exists():
            end = one(START)["start"]+R["cutoff_seconds"]
            if time.monotonic()>end-180:
                from third_report import invalid
                invalid("deadline")
                return 1
            env["FG_END"] = str(end)
        code = subprocess.call([sys.executable,"tests/forge/block.py",sys.executable,__file__,"measure"],env=env)
        if START.exists() and not SUMMARY.exists() and time.monotonic()>=one(START)["start"]+R["cutoff_seconds"]:
            from third_report import invalid
            invalid("measurement cutoff")
            return 1
        if code!=3:
            return code


if __name__=="__main__":
    if "FG_DEADLINE" not in os.environ:
        raise SystemExit("use forge.py third")
    sys.exit(block())

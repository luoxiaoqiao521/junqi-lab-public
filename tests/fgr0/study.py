"""FGR0 reproducible input mapping and bounded native runner. No trace goes to a log."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests/forge"))
import flag_loss
from fourth import compare_evidence
from records import CFG, C, OBS, RULES, LAYOUTS, digest, rows, OUT as OLD
from fast_check import CORE, FLAGS, compiler_env

OUT = ROOT / "data/derived/fgr0"
SPEC = HERE / "study.json"
S = json.loads(SPEC.read_bytes())
EXE = OUT / "study.exe"
EXPECTED = Counter(proved=153, line=383, none=232, unknown=399)
DEADLINE = time.monotonic() + C["block_seconds"] - 10


def check_settings():
    keys = """schema sample_seed split_seed case_count pilot_count judge_nodes judge_plies delay_cap
              comparison_depth comparison_nodes method_nodes extensions race_depth danger_centipoints
              clock_ms deep_nodes sim_seed sim_trials bundle_candidates selection_deals cycles per_cycle"""
    if (set(S)!=set(keys.split()) or any(type(v)!=int or v<=0 for v in S.values()) or
            S["schema"]!=1 or S["case_count"]!=30 or S["pilot_count"]>S["case_count"] or
            C["block_seconds"]>1150 or OLD.name!="rv2-hour4"):
        raise ValueError("invalid FGR0 settings")


check_settings()


def build():
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    subprocess.run([cl, *FLAGS, "/O2", "/MT", "/MP5", *CORE, HERE/"study.cpp", f"/Fe:{EXE}"],
                   cwd=OUT, env=env, check=True, timeout=180)


def text_hashes(path):
    raw = path.read_bytes()
    lf = raw.replace(b"\r\n",b"\n")
    return {sha256(b).hexdigest() for b in (raw,lf,lf.replace(b"\n",b"\r\n"))}


def source_meta():
    # Mixed Windows/LF archive. Admit an LF digest only for a verified CRLF-only conversion.
    ref = next(rows(OLD/"defences.jsonl"))
    for key, path in (("config_hash",CFG), ("rules_hash",RULES), ("observation_hash",OBS), ("layout_hash",LAYOUTS)):
        hashes = text_hashes(path) if path in (CFG, OBS) else {digest(path)}
        if ref[key] not in hashes:
            raise ValueError("changed input " + key)
    return ref


@lru_cache
def games():
    ref = source_meta()
    # Legacy losses() ties data checks to an obsolete EXE. Supply only the verified input hashes.
    original = flag_loss.metadata
    try:
        flag_loss.metadata = lambda: ref
        data = list(flag_loss.losses())
    finally:
        flag_loss.metadata = original
    if len(data)!=618:
        raise ValueError("loss count")
    return data


@lru_cache
def cases():
    result = []
    ref = source_meta()
    for index,(item,r,merged) in enumerate(zip(games(),rows(OLD/"defences.jsonl"),compare_evidence(),strict=True)):
        cycle,g,team = item
        if (any(r[k]!=ref[k] for k in ("layout_hash","rules_hash","observation_hash","config_hash")) or
                any(r[k]!=v for k,v in merged.items()) or (g["deal"],team,cycle,index)!=
                (r["seed"],r["loser"],r["cycle"],r["event"]) or
                flag_loss.flagged(g,team)!=[f["capture"] for f in r["flags"]]):
            raise ValueError("archive disagreement")
        for f in r["flags"]:
            result.append(dict(f,seed=g["deal"],team=team,game=index,event=len(result)))
    if Counter(x["status"] for x in result)!=EXPECTED:
        raise ValueError("changed census")
    return result


def sample():
    return random.Random(S["sample_seed"]).sample(
        [x for x in cases() if x["status"]=="none"],S["case_count"])


def encode(x):
    g = games()[x["game"]][1]
    head = [x[k] for k in ("seed","team","capture","first","roots","status")]
    head.extend(x["save"] or [0,0])
    suffix = f" {x['benchmark']}" if "benchmark" in x else ""
    return " ".join(map(str,head))+" "+flag_loss.moves_text(
        t["decision"]["move"] for t in g["turns"][:x["capture"]+1])+suffix+"\n"


def native(mode, stdin, *args):
    p = subprocess.run([EXE,mode,*args],input=stdin,capture_output=True,text=True,cwd=ROOT,
                       timeout=max(1,DEADLINE-time.monotonic()))
    if p.returncode:
        raise RuntimeError(f"{mode} failed {p.returncode} {p.stderr[:120]}")
    return [json.loads(line) for line in p.stdout.splitlines()]


def parallel(mode, items, *args):
    width = min(C["workers"],len(items))
    def run(group):
        return native(mode,"".join(map(encode,group)),*args)
    result = [None]*len(items)
    with ThreadPoolExecutor(width) as pool:
        for i,part in enumerate(pool.map(run,[items[i::width] for i in range(width)])):
            if len(part)!=len(result[i::width]):
                raise ValueError("incomplete native output")
            result[i::width] = part
    return [dict(header(x),**row) for x,row in zip(items,result,strict=True)]


def header(x):
    return {k:x[k] for k in ("seed","team","capture","game","event","status")}


def meta():
    ref = source_meta()
    return dict(schema=S["schema"],program=digest(EXE),config_hash=digest(SPEC),forge_hash=digest(CFG),
                rules_hash=digest(RULES),observation_hash=digest(OBS),archive_observation=ref["observation_hash"],
                layout_hash=ref["layout_hash"],source=digest(OLD/"defences.jsonl"),
                revision=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip())


def save(name, data):
    info = meta()
    with (OUT/(name+".jsonl")).open("x", encoding="utf8",newline="\n") as f:
        for row in data:
            f.write(json.dumps({**info,**row},separators=(",",":"),allow_nan=False)+"\n")


def census():
    start = time.monotonic()
    items = cases()
    results = native("census","".join(map(flag_loss.replay,games())))
    verified = []
    for (_,g,team),r in zip(games(),results,strict=True):
        if (g["result"],g["plies"],flag_loss.flagged(g,team))!=(r["result"],r["plies"],[c[0] for c in r["captures"]]):
            raise ValueError("replay failed")
        verified.extend(h for _,h in r["captures"])
    save("census",[dict(header(x),hash=h) for x,h in zip(items,verified,strict=True)])
    print("verified",len(verified),"captures",len(results),"games",time.monotonic()-start,flush=True)
    trial = parallel("pilot",sample()[:S["pilot_count"]])
    save("pilot",trial)
    mean = sum(x["seconds"] for x in trial)/len(trial)
    print("pilot",len(trial),"average",mean,"estimated serial seconds",mean*EXPECTED["none"])


def load(name):
    return list(rows(OUT/(name+".jsonl")))


def split():
    deals = sorted({x["seed"] for x in cases() if x["status"]=="proved"})
    return set(random.Random(S["split_seed"]).sample(deals,len(deals)//2))


def extract():
    held = split()
    data = parallel("extract",[x for x in cases() if x["status"] in ("proved","line")])
    save("delay",[x for x in data if x["status"]=="line"])
    for name,hold in [("dev",False),("sealed",True)]:
        subset = [x for x in data if x["status"]=="proved" and (x["seed"] in held)==hold]
        save(name+"-audit",subset)
        suite = [{k:x[k] for k in (*header(x),"ply","hash","answer","deeper")}
                 for x in subset if x["deeper"]==1 and not x["later_unknown"]]
        save(name,suite)
        if hold:
            for prefix in ("sealed","sealed-audit"):
                (OUT/(prefix+".jsonl")).chmod(0o444)
        print(name,len(subset),"suite",len(suite),"deeper",Counter(x["deeper"] for x in subset))


def prerequisites():
    if [header(x) for x in load("census")]!=[header(x) for x in cases()] or len(load("pilot"))!=S["pilot_count"]:
        raise ValueError("incomplete census")


ARMS = ("plain","extend","race")


def soundness(known):
    reference = [header(x) for x in cases() if x["status"] in ("proved","none")]
    if [header(x) for x in known]!=reference:
        raise ValueError("incomplete calibration")
    return {arm:dict(false_proof=sum(x[arm]["v"]>0 and x["status"]=="none" for x in known),
                     false_disproof=sum(x[arm]["v"]<0 and x["status"]=="proved" for x in known),
                     resolved=sum(x[arm]["v"]!=0 for x in known)) for arm in ARMS}


def solve():
    known = parallel("methods",[x for x in cases() if x["status"] in ("proved","none")],"7")
    save("known",known)
    errors = soundness(load("known"))
    print("calibration",errors,flush=True)
    mask = sum(1<<i for i,arm in enumerate(ARMS) if not errors[arm]["false_proof"])
    if not mask&1:
        raise ValueError("unsound control")
    data = parallel("methods",[x for x in cases() if x["status"]=="unknown"],str(mask))
    save("unknown",[dict(x,known_hash=digest(OUT/"known.jsonl")) for x in data])
    print("resolved",{a:sum(x[a]["v"]!=0 for x in data) for a in ARMS if a in data[0]})


def battery():
    # Serial clock measurements to avoid scheduling interference from sibling benchmarks.
    panel = load("sealed")
    items = [dict(cases()[x["event"]],benchmark=x["ply"]) for x in panel]
    result = native("battery","".join(map(encode,items)))
    if any((x["hash"],x["ply"])!=(p["hash"],p["ply"]) for x,p in zip(result,panel,strict=True)):
        raise ValueError("changed test position")
    save("battery",[dict(header(x),**r) for x,r in zip(items,result,strict=True)])
    save("power",[dict(seed=S["sim_seed"],event=i,**x) for i,x in enumerate(native("power",""))])


def horizon():
    data = parallel("horizon",[x for x in cases() if x["status"]=="none"])
    sampled = {x["event"] for x in sample()}
    save("horizon",[dict(x,sampled=x["event"] in sampled) for x in data])
    print("horizon",len(data),"exact",sum(x["exact"] for x in data),
          "judge_seconds",sum(x["judge_seconds"] for x in data))


def followup():
    base = load("horizon")
    if len(base)!=EXPECTED["none"] or any(x["search_roots"]!=1 for x in base):
        raise ValueError("opening saturation not established")
    study = [dict(cases()[x["event"]],benchmark=x["boundary"]) for x in base if x["sampled"]]
    extra = parallel("refine",study)
    save("refine",extra)
    print("refined",len(extra),"exact",sum(x["exact"] for x in extra),flush=True)
    lookup = parallel("rise",[cases()[x["event"]] for x in base])
    save("rise",lookup)
    print("change measured",len(lookup),"roots",sum(x["roots"] for x in lookup))


def probe():
    # Re-score branches cut short by the per-depth comparison cap. Development split only for budget trials.
    extra = [x for x in load("delay") if len(x["gaps"])<x["depth"]]
    panel = load("dev")+extra
    items = [dict(cases()[x["event"]], benchmark=" ".join(map(str,[x["ply"],*x["answer"]]))) for x in panel]
    data = parallel("probe",items)
    if any(r["hash"]!=x["hash"] for x,r in zip(panel,data,strict=True)):
        raise ValueError("wrong probe root")
    save("probe",data)
    print("development",Counter(x["pass"] for x in data if x["status"]=="proved"),"extra",len(extra))


def replay(key):
    seed,team,ply,position = map(int,key.split("/"))
    if seed in split():
        raise ValueError("sealed deal")
    prior = {x["event"]:x["boundary"] for x in load("horizon")}
    count = 0
    for name in ("dev-audit","delay","refine","unknown"):
        for row in load(name):
            if (row["seed"],row["team"],row["ply"],int(row["hash"]))!=(seed,team,ply,position):
                continue
            x = cases()[row["event"]]
            if name=="refine":
                fresh, = parallel("refine",[dict(x,benchmark=prior[row["event"]])])
            elif name=="unknown":
                mask = sum(1<<i for i,k in enumerate(ARMS) if k in row)
                fresh, = parallel("methods",[x],str(mask))
                for arm in ARMS:
                    if arm in fresh:
                        fresh[arm].pop("seconds")
                        row[arm].pop("seconds")
            else:
                fresh, = parallel("extract",[x])
            if any(row[k]!=v for k,v in fresh.items()):
                raise ValueError("changed result")
            count += 1
    if not count:
        raise ValueError("unknown example")
    print("verified references",count)


if __name__=="__main__":
    os.chdir(ROOT)
    OUT.mkdir(parents=True,exist_ok=True)
    if sys.argv[1]=="build":
        build()
    elif sys.argv[1]=="census":
        census()
    elif sys.argv[1]=="replay" and len(sys.argv)==3:
        replay(sys.argv[2])
    elif sys.argv[1] in ("extract","horizon","solve","battery","followup","probe"):
        prerequisites()
        dict(extract=extract,horizon=horizon,solve=solve,battery=battery,followup=followup,probe=probe)[sys.argv[1]]()
    else:
        raise SystemExit("unknown stage")

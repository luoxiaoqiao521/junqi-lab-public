"""Local FGR0 acceptance. Reads controller assets, prints only aggregate checks and fingerprints."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import stat
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"fgr0"))
from study import (cases, games, header, split, sample, load, source_meta, native, parallel, flag_loss, replay,
                   S, C, SPEC, OLD, OUT, HERE, ARMS, EXPECTED, digest, soundness, prerequisites, CFG, OBS, text_hashes)
from tables import NAMES, BOARD, render, gap, comparison

SEALED = "61b703f7a73ed8226973e114bfa061ecf23919cf7d51fc682254aa343e9f1041"


def identity(row):
    return [row[k] for k in (*header(row),"ply","hash","answer","deeper")]


def frozen(data):
    h = sha256()
    for row in data:
        h.update(json.dumps(identity(row),separators=(",",":")).encode())
    return h.hexdigest()


def provenance():
    source = source_meta()
    cfg,spec,obs = text_hashes(CFG),text_hashes(SPEC),text_hashes(OBS)
    if digest(OLD/"defences.jsonl")!="7ecfca29af957f6ab60f4eb39ef9f33b5b2ee77c3d15c972058d273a27d20c5a":
        return False
    analysis, = flag_loss.rows(OLD/"analysis.jsonl")
    if analysis["champion"]!="v51pack" or C["nodes"]!=20000 or C["rules"]!="config/ruleset-selfplay-cw-v2.json":
        return False
    for name in ("census","pilot","dev","dev-audit","sealed","sealed-audit","delay","horizon",
                 "rise","refine","known","unknown","battery","power","probe"):
        data = load(name)
        if not data or len({x["event"] for x in data})!=len(data):
            return False
        if any(x["config_hash"] not in spec or x["forge_hash"] not in cfg or x["observation_hash"] not in obs or
               x["layout_hash"]!=source["layout_hash"] or
               x["archive_observation"]!=source["observation_hash"] or x["rules_hash"]!=source["rules_hash"] or
               len(x["program"])!=64 or x["source"]!=data[0]["source"] for x in data):
            return False
        if data[0]["source"]!=digest(OLD/"defences.jsonl"):
            return False
        if name!="power" and any(header(x)!=header(cases()[x["event"]]) for x in data):
            return False
    return True


def census():
    prerequisites()
    replay = native("census","".join(map(flag_loss.replay,games())))
    if any((g["result"],g["plies"])!=(r["result"],r["plies"]) for (_,g,_),r in zip(games(),replay,strict=True)):
        return False
    return ([(x["game"],x["capture"],x["hash"]) for x in load("census")]==
            [(i,c,h) for i,r in enumerate(replay) for c,h in r["captures"]] and
            [header(x) for x in load("pilot")]==[header(x) for x in sample()[:S["pilot_count"]]])


def tactics():
    held = split()
    for name,hold in (("dev",False),("sealed",True)):
        audit = load(name+"-audit")
        if [header(x) for x in audit]!=[header(x) for x in cases() if x["status"]=="proved" and (x["seed"] in held)==hold]:
            return False
        suite = load(name)
        if not suite or list(map(identity,suite))!=[identity(x) for x in audit if x["deeper"]==1 and not x["later_unknown"]]:
            return False
        if hold and (frozen(suite)!=SEALED or any((OUT/f"{n}.jsonl").stat().st_mode & stat.S_IWRITE
                                                  for n in ("sealed","sealed-audit"))):
            return False
    delay = load("delay")
    if [header(x) for x in delay]!=[header(x) for x in cases() if x["status"]=="line"]:
        return False
    if any(not 1<=x["gain"]<=S["delay_cap"] or (x["gain"]==S["delay_cap"])!=(x["bound"]==1) for x in delay):
        return False
    for data in (load("dev-audit")+load("sealed-audit"),delay):
        if any(x["ply"]<cases()[x["event"]]["first"] or x["ply"]>=x["capture"] or x["depth"]<1 or
               x["seen"]!=next((d for d,v in enumerate(x["gaps"],1) if v<=1e-5),0) for x in data):
            return False
        examples = Counter(x["motif"] for x in data if x["seed"] not in held)
        if set(examples)!=set(NAMES) or min(examples.values())<3:
            return False
    prior = load("dev")+[x for x in delay if len(x["gaps"])<x["depth"]]
    if any((x["event"],x["hash"])!=(r["event"],r["hash"]) for x,r in zip(prior,load("probe"),strict=True)):
        return False
    return all(gap(x) is not None for x in load("dev-audit")+load("sealed-audit")+delay)


def horizons():
    data = load("horizon")
    selected = {x["event"] for x in sample()}
    if [header(x) for x in data]!=[header(x) for x in cases() if x["status"]=="none"]:
        return False
    for x in data:
        i = x["boundary"]-x["start"]
        if (x["sampled"]!=(x["event"] in selected) or len(x["before"])!=x["capture"]-x["start"] or
                not 0<=i<=len(x["before"]) or any(v!=-1 for v in x["before"][i:]) or
                (i and x["before"][i-1]==-1) or bool(x["exact"])!=bool(i and x["before"][i-1]==1)):
            return False
    if [header(x) for x in load("rise")]!=[header(x) for x in data]:
        return False
    if any(x[k]!=-1 and not 0<x[k]<=x["capture"] for x in data+load("rise") for k in ("static","search")):
        return False
    prior = {x["event"]:x for x in data if x["sampled"]}
    extra = load("refine")
    return (set(prior)==selected=={x["event"] for x in extra} and len(extra)==30 and
            all(x["start"]<=x["boundary"]<=prior[x["event"]]["boundary"] and x["board"] in BOARD and
                x["ply"]==x["boundary"]-1 and (not prior[x["event"]]["exact"] or x["exact"]) for x in extra))


def calibration():
    known,unknown = load("known"),load("unknown")
    passed = {k for k,e in soundness(known).items() if not e["false_proof"]}
    if "plain" not in passed or [header(x) for x in unknown]!=[header(x) for x in cases() if x["status"]=="unknown"]:
        return False
    expected = digest(OUT/"known.jsonl")
    if any(set(ARMS).intersection(x)!=passed or x["known_hash"]!=expected for x in unknown):
        return False
    if any(x[k]["v"] not in (-1,0,1) or not 0<=x[k]["nodes"]<=S["method_nodes"] or
           (not x[k]["v"] and x[k]["nodes"]!=S["method_nodes"]) for x in known+unknown for k in ARMS if k in x):
        return False
    if any(len({x[k]["v"] for k in passed}-{0})>1 for x in unknown):
        return False
    return (any(x["extend"]["extensions"] for x in known) and any(x["race"]["races"] for x in known)
            and all(comparison(unknown,k)[1]<comparison(unknown,k)[2] for k in passed-{"plain"}))


def negative_controls():
    known = load("known")
    for status,v,key in (("proved",-1,"false_disproof"),("none",1,"false_proof")):
        i = next(i for i,x in enumerate(known) if x["status"]==status)
        corrupted = known.copy()
        corrupted[i] = dict(known[i],race={"v":v})
        if soundness(corrupted)["race"][key]!=soundness(known)["race"][key]+1:
            return False
    sealed = load("sealed")
    sealed[0]["answer"] = []
    if frozen(sealed)==SEALED:
        return False
    try:
        soundness(known[:-1])
    except ValueError:
        return True
    return False


def battery():
    panel = load("sealed")
    data = load("battery")
    if any((p["event"],p["ply"],p["hash"])!=(x["event"],x["ply"],x["hash"]) or
           not (x["seconds"]>0 and 0<x["nodes"]<=C["nodes"] and x["deep_depth"]>=x["depth"])
           for p,x in zip(panel,data,strict=True)):
        return False
    sim = load("power")
    if [(x["mode"],x["elo"]) for x in sim]!=[(m,e) for m in range(3) for e in (0,10,20,30)]:
        return False
    return all(sum(x[k] for k in ("H1","H0","open","skip"))==x["trials"]==S["sim_trials"] and
               0<=x["miss"]<=x["eligible"]<=x["trials"] and all(x[k]==v for k,v in r.items())
               for x,r in zip(sim,native("power",""),strict=True))


def replay_examples():
    # Final executable reproduces data from earlier staged builds. Rejudge every sealed and dev tactic.
    replay("209010/0/60/1313987883365538877")
    selected = {x["event"] for x in load("dev")+load("sealed")}
    for key in NAMES:
        selected.add(next(x["event"] for x in load("delay") if x["motif"]==key))
    audit = load("dev-audit")+load("sealed-audit")+load("delay")
    refs = [x for x in audit if x["event"] in selected]
    result = parallel("extract",[cases()[x["event"]] for x in refs])
    if any(any(r[k]!=v for k,v in x.items()) for r,x in zip(refs,result,strict=True)):
        return False
    subset = load("known")[:3]+[x for x in load("unknown") if any(x[k]["v"] for k in ARMS if k in x)]
    for row in subset:
        mask = sum(1<<i for i,k in enumerate(ARMS) if k in row)
        r, = parallel("methods",[cases()[row["event"]]],str(mask))
        if any(r[a][k]!=row[a][k] for a in ARMS if a in row for k in ("v","nodes","extensions","races")):
            return False
    sample_rows = load("horizon")[:3]
    for mode,saved in (("horizon",sample_rows),("rise",load("rise")[:3])):
        rerun = parallel(mode,[cases()[x["event"]] for x in saved])
        if any(any(k!="judge_seconds" and r[k]!=v for k,v in x.items())
               for r,x in zip(saved,rerun,strict=True)):
            return False
    return True


def main():
    gates = dict(configuration=provenance(),census=census(),tactics=tactics(),horizons=horizons(),
                 calibration=calibration(),negative_controls=negative_controls(),battery=battery(),replay=replay_examples(),
                 report=render()==(HERE/"RESULTS.md").read_text(encoding="utf8"))
    print(json.dumps(dict(gates=gates,counts=dict(EXPECTED),sealed=len(load("sealed")),dev=len(load("dev")),
                          suite_sha256=digest(OUT/"sealed.jsonl"),config_sha256=digest(SPEC),
                          table_sha256=digest(HERE/"RESULTS.md")),sort_keys=True))
    return 0 if all(gates.values()) else 1


if __name__=="__main__":
    sys.exit(main())

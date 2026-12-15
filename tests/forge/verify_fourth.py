"""Audit loss coverage, independent deal split, gate-before-screen order and decision records."""
from concurrent.futures import ThreadPoolExecutor
import os
import random
import sys
from flag_loss import CLASSES, flagged, replay, losses
from fourth import (OUT, ROOT, OLD, C, F, N, P, R, CHAMP, NAMES, GATES, PANEL, BASE, TRAIN, FIT, MODEL,
                    SENTINELS, START, EVIDENCE, STRICT, DIAG, PLAN, SUMMARY, rows, one, done, invoke, digest,
                    schedule, fit, weight_text, triggers, entrants, compare_evidence)
from fourth_report import (ANALYSIS, NEXT, LOSSES, FACTS, LADDER, diagnosis, page, statistics4, findings, forecast, pairs)
from round_panel import match_exact, encode
from round_gates import compare
from stream import verify_controls
from verify_second import measured, same_metadata
from verify_third import check_series


def archived_loss_coverage():
    data = list(rows(EVIDENCE))
    source = list(losses())
    if len(data)!=len(source) or len(data)!=len({(r["seed"],r["loser"]) for r in data}):
        return False
    for (cycle,g,team),r,merged in zip(source,data,compare_evidence(),strict=True):
        if (any(r[k]!=v for k,v in merged.items()) or r["seed"]!=g["deal"] or r["loser"]!=team
                or r["cycle"]!=cycle or [x["capture"] for x in r["flags"]]!=flagged(g,team)):
            return False
        for x in r["flags"]:
            if ((x["first"]>=0)!=(x["status"] in ("proved","line"))
                    or x["decisive"]>=0 and x["status"]!="proved"):
                return False
            if x["first"]>=0:
                t = g["turns"][x["first"]]
                if not (t["decision"]["seat"]%2==team and t["decision"]["move"]!=x["save"]
                        and 0<x["capture"]-x["first"]<=F["defence_plies"]):
                    return False
    groups = diagnosis()["groups"]
    return (all(len(g["references"])==3 for g in groups.values())
            and sum(g["count"] for g in groups.values())>=40 and set(groups)==set(CLASSES)
            and one(START)["source"]==digest(OLD/"cycles.jsonl"))


def repeat_examples(reference=None):
    source = list(losses())
    refs = {ref for r in diagnosis()["groups"].values() for ref in r["references"]}
    if reference is not None:
        refs.intersection_update([reference])
    selected = {}
    for i,r in enumerate(rows(EVIDENCE)):
        for x in r["flags"]:
            key = f"{r['seed']}/A{r['a_team']}/{x['first']}/{x['capture']}"
            if key in refs:
                if key in selected:
                    return False
                selected[key] = i,x
    if not refs or selected.keys()!=refs:
        return False
    items = [(i,source[i]) for i in sorted({i for i,x in selected.values()})]
    def repeat(item):
        return invoke(mode,stdin=replay(item[1]),exe=ROOT/"build/forge.exe")[0]
    with ThreadPoolExecutor(C["workers"]) as pool:
        for mode,path in [("flags",STRICT),("save",DIAG),("exposure",PLAN)]:
            records = list(rows(path))
            for (i,g),result in zip(items,pool.map(repeat,items),strict=True):
                if any(records[i][k]!=v for k,v in result.items()):
                    return False
    if reference is not None:
        _,x = selected[reference]
        print(reference,x["class"],x["status"],"earlier_unknown",x["earlier_unknown"])
    return True


def sentinels():
    controls = one(SENTINELS)
    old = one(OLD/"sentinels.jsonl")["stream"]
    for g in old["games"]:
        g["A"]=g["B"]=CHAMP
    checks = verify_controls(old,controls["stream"])
    return (controls["checks"]==checks and all(r["passed"] for r in checks.values()) and same_metadata(controls)
            and len(controls["stream"]["games"])==2*(P["aa_pairs"]+P["known_pairs"]))


def training():
    result = one(FIT)
    data = list(rows(TRAIN))
    specs = schedule()
    if len(data)!=len(specs) or len(data)!=len(set(g["deal"] for g in data)):
        return False
    for i,(g,spec) in enumerate(zip(data,specs,strict=True)):
        if ((g["deal"],g["nodes"],g["hold"])!=spec or g["event"]!=i or g["champion"]!=CHAMP
                or len(g["moves"])!=g["plies"] or not same_metadata(g) or not 0<=g["random"]<=F["opening_plies"]):
            return False
    reproduced = fit(data)
    held = [g["deal"] for g in data if g["hold"]]
    less = fit(g for g in data if not g["hold"] or g["deal"]==held[0])
    return (result["model"]==digest(MODEL) and result["source"]==digest(TRAIN) and len(result["weights"])==34
            and all(result[k]==v for k,v in reproduced.items()) and len(result["counts"])==len(data)
            and all(4<=v<=8 for v in result["counts"]) and result["weights"]==less["weights"]
            and any(g["random"] for g in data) and MODEL.read_text()==weight_text(result)
            and all(0<=result[k]<=1 for k in ("brier","prior")) and set(n for d,n,h in specs)=={5000,10000,20000,40000})


def gates():
    data = list(rows(EVIDENCE))
    panel = list(rows(PANEL))
    base = one(BASE)
    if (len(panel)!=200 or digest(PANEL)!=digest(OLD/"bank.jsonl") or not measured(base,panel)
            or match_exact(one(OLD/"pack.jsonl")["trial"],base)):
        return False
    ranked = sorted(diagnosis()["groups"].items(),key=lambda kv:-kv[1]["count"])
    for i,(gate,name) in enumerate(zip(rows(GATES),NAMES,strict=True)):
        historical = triggers(data,name)
        if gate["name"]!=name or historical!=gate["historical"] or not historical["target_hits"]:
            return False
        if i<2 and historical["target"]!=ranked[i][0]:
            return False
        probe = OUT/f"probe-{name}.jsonl"
        trial = one(probe)
        check = invoke("bench",name,N,0,stdin=encode(panel),exe=ROOT/"build/forge.exe")
        if (not same_metadata(trial) or not measured(trial,panel) or gate["source"]!=digest(probe)
                or match_exact(trial,{"results":check}) or sum(r["triggers"] for r in check)!=gate["triggers"]
                or any(gate[k]!=v for k,v in compare(trial,base).items())):
            return False
        if (gate["status"]=="enter")!=bool(gate["changed"] and gate["ratio"]>=R["speed_floor_percent"]/100):
            return False
    return True


def series():
    trials = done()
    if list(trials)!=entrants():
        return False
    for name in NAMES:
        path = OUT/f"matches-{name}-S.jsonl"
        if name not in trials:
            if path.exists():
                return False
            continue
        expected = (name,CHAMP,F["candidate_seed"]+NAMES.index(name)*P["seed_stride"],"S",P["cap"],[N,N])
        if path.stat().st_mtime_ns<GATES.stat().st_mtime_ns or not check_series(trials[name],expected):
            return False
    return True


def receipt():
    report = one(SUMMARY)
    trials = done()
    accepted = [r for r in trials.values() if r["decision"]==1]
    eligible = [(g["deal"],g["a_team"]) for r in trials.values() for pair in pairs(r)
                for g in pair["games"] if g["a_score"]==1]
    sample = random.Random(P["judge_seed"]).sample(eligible,min(P["judge_games"],len(eligible)))
    if [(g["deal"],g["a_team"]) for g in rows(LOSSES)]!=sample:
        return False
    for r,p in zip(accepted,rows(NEXT),strict=True):
        if (p["name"]!=r["name"] or p["next_seed"]!=r["seed"]+C["S"]["cap"] or p["scores"]
                or p["pairs"] or p["llr"] or p["source"]!=digest(SUMMARY) or p["champion"]!=CHAMP):
            return False
    if (report["diagnosis"]!=diagnosis() or report["analysis"]!={k:statistics4(r) for k,r in trials.items()}
            or report["problems"]!=findings() or report["gates"]!=list(rows(GATES)) or report["trials"]!=trials):
        return False
    return (same_metadata(report) and report["cycle_verdict"]==("productive" if accepted else "empty")
            and report["checks"]==one(SENTINELS)["checks"] and report["curve"]==one(OLD/"cycles.jsonl")["curve"]
            and all(report[k]==v for k,v in one(ANALYSIS).items()) and report["elapsed"]<3600
            and one(LADDER)["champion"]==report["champion"]==CHAMP and report["ladder"]==digest(LADDER)
            and report["facts"]==digest(FACTS) and page(report)==FACTS.read_text(encoding="utf8")
            and report["forecast"]==forecast(trials) and report["outcome"]==digest(FIT)
            and all(term not in page(report) for term in ("layouts","turns","moves","prefix","weights"))
            and all(g["judged"]==g["plies"] and g["a_score"]==1 and g["B"]==CHAMP for g in rows(LOSSES))
            and all(r["seconds"]<1200 for r in rows(OUT/"blocks.jsonl")))


def verify():
    return dict(coverage=archived_loss_coverage(),examples=repeat_examples(),sentinels=sentinels(),
                outcome=training(),gates=gates(),prefix=series(),verdict_facts=receipt())


if __name__=="__main__":
    if len(sys.argv)!=2 or "FG_DEADLINE" not in os.environ:
        sys.exit("use block.py python tests/forge/verify_fourth.py DEAL/Ax/DEFENCE/CAPTURE")
    sys.exit(0 if repeat_examples(sys.argv[1]) else 1)

"""Replay development and race evidence. Never request or re-read a sealed position."""
from collections import Counter
import json
import os
import sys
import time

from fifth_data import (CHAMP, C, HASH, F, LEDGER, N, NAMES, OLD, OUT, P, PANEL, PILOT, ROOT, S,
                        check, digest, fixtures, metadata, one, rows, stage, verdict)
from fifth_panel import admission, bench, counts, phase, puzzles, read_suite, victories
from fifth_race import bundle_members, eliminate, outcomes, status
from measure import bins, elo
from round_gates import compare
from round_panel import match_exact


def validate_controls():
    controls = stage("controls")
    for label,v in controls["checks"].items():
        path = PILOT/f"whole-{label}.jsonl"
        scores = [r["bin"] for r in rows(path) if not r["surplus"]]
        assert v["source"]==digest(path) and v["scores"]==scores
        assert all(v[k]==x for k,x in verdict(scores).items())
        assert not v["futile"] and v["decision"]==int(label=="double")
    assert set(controls["checks"])=={"aa","double"}
    for name,n in zip(NAMES,F["opportunities"],strict=True):
        t = stage("ceiling")["tests"][name]
        assert t["elo"]==n*F["gain_elo"]/F["defendable"]
        assert t["enter"]==(t["elo"]>=C["S"]["elo1"])
    assert digest(PILOT/"pilot.jsonl")==F["pilot_sha256"]


def validate_panel():
    evidence = stage("panel")
    bank,dev = list(rows(PANEL)),read_suite("dev")
    won = victories(dev)
    expected = [CHAMP]+[n for n in NAMES if stage("ceiling")["tests"][n]["enter"]]
    assert evidence["names"]==expected and digest(PANEL)==F["bank_sha256"] and len(bank)==200
    assert evidence["phases"]==[phase(r["ply"]) for r in won]==[phase(r["ply"]) for r in dev]
    assert len({(r["deal"],r["ply"]) for r in won})==35
    base = evidence["probes"][CHAMP]
    assert not match_exact(base,one(OLD/"champion.jsonl"))
    trials = puzzles(dev,expected)
    for a,b in zip(evidence["trials"],trials,strict=True):
        assert all(a[k]==b[k] for k in ("seed","ply","hash"))
        for old,new in zip(a["trials"],b["trials"],strict=True):
            assert all(old[k]==v for k,v in new.items() if k!="seconds")
    for i,name in enumerate(expected):
        info = evidence["gates"][name]
        measured = evidence["probes"][name]
        replay = bench(name,bank)
        assert not match_exact(measured,replay)
        assert info["panel"]["replaced"]==sum(r["comparisons"] for r in replay["results"])
        assert info["panel"]["triggered"]==sum(r["triggers"]>0 for r in replay["results"])
        win = bench(name,won)
        assert not match_exact(evidence["wins"][name],win)
        if not i:
            assert info["won_changed"]==0
        assert info["won_changed"]==sum(r["move"]!=p["actual"] for r,p in zip(win["results"],won))
        assert info["won_triggered"]==sum(r["triggers"]>0 for r in win["results"])
        assert info["dev"]==counts(trials,i)
        assert all(info["panel"][k]==v for k,v in compare(measured,base).items())
        decision = admission(name,info["panel"],info["dev"],counts(trials,0)) if i else "base"
        assert info["status"]==decision


def validate_pairs(path,name,series,bundle=False):
    assert digest(path)==series["source"] and series["outcomes"]==outcomes(path)
    scores = series["scores"]
    data = list(rows(path))
    assert len(data)==len(scores)+series.get("surplus",0)
    for i,r in enumerate(data):
        assert check(r)["event"]==i and r["seed"]==series["seed"]+i and r["surplus"]==(i>=len(scores))
        assert [r["bin"]]==bins(r["games"])
        assert all((g["deal"],g["A"],g["B"],g["nodes_a"],g["nodes_b"])==
                   (r["seed"],name,CHAMP,N,N) for g in r["games"])
        assert all(t["decision"]["nodes"]<=N for g in r["games"] for t in g["turns"])
        assert all([t["ply"] for t in g["turns"]]==list(range(g["plies"])) for g in r["games"])
        if not r["surplus"]:
            assert scores[i]==r["bin"]
    assert series["elo"]==elo(scores) and len(scores)<=P["cap"]
    assert verdict(scores,bundle)==series["test"] and series["test"]["pairs"]==len(scores)


def validate_screen():
    screen = stage("screen")
    panel = stage("panel")["gates"]
    assert screen["panel"]==digest(OUT/"panel.jsonl")
    active = [name for name in NAMES if name in panel and panel[name]["status"]=="enter"]
    assert active==list(screen["series"])
    for name,r in screen["series"].items():
        assert r["seed"]==F["screen_seed"]+P["seed_stride"]*NAMES.index(name)
        validate_pairs(OUT/f"race-{name}.jsonl",name,r)
    target = F["race_first"]
    for round_ in screen["rounds"]:
        assert round_["target"]==target and round_["entered"]==active
        current = {}
        for n in active:
            scores = screen["series"][n]["scores"][:target]
            v = verdict(scores)
            current[n] = dict(status=status(v,P["cap"]),scores=scores)
            assert len(scores)==target or current[n]["status"]!="live"
        active = eliminate(active,current,panel)
        assert round_["keep"]==active and round_["statuses"]=={n:r["status"] for n,r in current.items()}
        for name,r in current.items():
            if name not in active:
                assert screen["series"][name]["status"]==r["status"]
        target = min(target*2,P["cap"])
    assert not active and screen["members"]==bundle_members(screen["series"])


def validate_bundle():
    result = stage("confirm")
    assert result["screen"]==digest(OUT/"screen.jsonl") and result["members"]==stage("screen")["members"]
    assert result["seed"]==F["bundle_seed"] and result["cycle"]==1
    if result["members"]:
        assert len(result["scores"])==S["per_cycle"] and result["status"]==status(result["test"],1200)
        validate_pairs(OUT/"bundle-1.jsonl","+".join(result["members"]),result,True)
    else:
        assert result["status"]=="skip" and not result["scores"] and not (OUT/"bundle-1.jsonl").exists()
    # No interim C boundary is a decision, no reset between 150-deal batches.
    prefix = [4]*60+[0]*60+[0,4]*15
    assert verdict(prefix,True)["decision"]==0 and verdict(prefix+[4]*150,True)["pairs"]==300
    assert verdict([4]*150+[0]*150,True)["pairs"]==150
    tied = {n:dict(scores=[2]*20,status="live") for n in NAMES}
    assert eliminate(NAMES,tied,{n:dict(dev=dict(solved=0)) for n in NAMES})==NAMES[:2]
    assert not bundle_members(tied)


def validate_sealed():
    result = stage("sealed")
    marker = stage("sealed-open")
    assert marker["source"]==result["suite"]==F["sealed_sha256"]
    assert result["freeze"]==marker["freeze"]==digest(OUT/"confirm.jsonl")
    names = [CHAMP,*NAMES]
    members = stage("confirm")["members"]
    if len(members)>1:
        names.append("+".join(members))
    assert list(result["results"])==names
    keys = ("solved","failed","unknown")
    champion = result["results"][CHAMP]
    for name,r in result["results"].items():
        before,after = Counter(),Counter()
        for key,count in r["transitions"].items():
            a,b = key.split("->")
            assert 0<count<=30 and (name!=CHAMP or a==b)
            before[a]+=count
            after[b]+=count
        for totals,player in ((before,champion),(after,r)):
            assert [totals[k] for k in ("1","-1","0")]==[player[k] for k in keys]
            assert sum(totals.values())==sum(player[k] for k in keys)==30
        assert all(0<=r[k]<=30 for k in ("changed","triggered","replaced"))
    assert not any(k in result for k in ("trials","moves","answers"))


def validate_build():
    # Replay the three cited development positions with the standard build as well.
    examples = ((210041,90),(160079,119),(120020,104))
    dev = {(r["seed"],r["ply"]):r for r in read_suite("dev")}
    earlier = {(r["seed"],r["ply"]):r for r in stage("panel")["trials"]}
    fresh = puzzles([dev[k] for k in examples],[CHAMP,*NAMES],exe=ROOT/"build/forge.exe")
    for i,(key,result) in enumerate(zip(examples,fresh,strict=True),1):
        trials = result["trials"]
        assert trials[0]["pass"]==-1 and trials[i]["pass"]==1
        for a,b in zip(earlier[key]["trials"],trials,strict=True):
            assert all(a[k]==v for k,v in b.items() if k!="seconds")


def verify(final):
    if OUT.name!="rv2-cycle5":
        raise ValueError("wrong fifth directory")
    os.environ["FG_DEADLINE"] = str(time.monotonic()+C["block_seconds"]-5)
    expected = ["controls","ceiling","panel","screen","confirm"]+(["sealed"] if final else [])
    ledger = list(rows(LEDGER))
    for index,(name,r) in enumerate(zip(expected,ledger[:len(expected)],strict=True)):
        assert check(r)["stage"]==name and r["source"]==digest(OUT/(name+".jsonl"))
        assert r["event"]==index and 0<=r["seconds"]==stage(name)["seconds"]<=F["seconds"][name]
    phases = ["prepare","screen","confirm"]+(["sealed"] if final else [])
    runs = list(rows(OUT/"blocks.jsonl"))[:len(phases)]
    assert [r["action"] for r in runs]==phases
    assert all(r["task"]=="fifth.py" and r["returncode"]==0 and 0<r["seconds"]<=C["block_seconds"] for r in runs)
    assert sum(r["seconds"] for r in ledger[:len(expected)])<=sum(r["seconds"] for r in runs)
    spent = sum(r["seconds"] for r in rows(PILOT/"blocks.jsonl"))+sum(r["seconds"] for r in runs)
    assert spent<=C["max_lock_seconds"]
    if not final:
        assert not (OUT/"sealed-open.jsonl").exists()
    tests = [fixtures,validate_controls,validate_panel,validate_screen,validate_bundle]
    if final:
        tests.extend([validate_sealed,validate_build])
    for action in tests:
        action()
    return dict(gates={action.__name__:True for action in tests},seconds=spent,program=metadata()["program"],
                config=HASH,ledger=digest(LEDGER),members=stage("confirm")["members"],
                terminal={n:r["status"] for n,r in stage("screen")["series"].items()})


if __name__=="__main__":
    print(json.dumps(verify(sys.argv[1:]!=["pre-seal"]),sort_keys=True))

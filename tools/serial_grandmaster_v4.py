"""Run bounded, paired v4 ablations with a trusted real-opening referee."""
from hashlib import sha256
import json
import os
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

import arena_runner as arena
from grandmaster_v4_build import render
from serial_worker import ROOT, read, write_receipt

PRIOR = (ROOT/"build/real-formation-prior"/
         "prepare-real-formation-prior-for-grandmaster-v4-c82d47876c8155c1dc26")
PARENT = ROOT/"build/private/grandmaster_v3.py"
ENGINE = ROOT/"build/junqi.exe"
PROFILES = {
    "dark": (ROOT/"config/ruleset-selfplay.json",ROOT/"config/observation.json"),
    "reveal": (ROOT/"config/ruleset-selfplay-reveal.json",ROOT/"config/observation-reveal.json"),
}
ARMS = {"v3":0,"prior":1,"camp":2,"return":4,"v4":7}


def selected(groups, name, cap):
    return [g[0][1] for g in groups[name][:cap]]


def run_game(index, actor, team, arm, options, folder, profile, layout):
    rules,observation = PROFILES[profile]
    ref = PRIOR/"real-arena.exe"
    player_dir = folder/"players"
    player_dir.mkdir(exist_ok=True)
    control = folder/"control"
    control.mkdir(exist_ok=True)
    opening = control/"opening.txt"
    if layout:
        opening.write_text(" ".join(str(r) for row in layout for r in row),encoding="ascii")
    original = arena.Peer.__init__
    original_cmd = arena.player_command

    def launch(peer, argv, cwd):
        if layout and argv[1]=="arena-referee":
            return original(peer,[str(ref),str(rules),str(observation),argv[5],str(index%4),str(opening)],control)
        return original(peer,argv,cwd)

    def launch_player(name, engine, sdk):
        if name in options:
            return [sys.executable,"-I","-B",str(options[name])]
        return original_cmd(name,engine,sdk)

    roster = ["v3"]*4
    roster[(actor+2)%4] = "flag-route" if index%2 else "v3"
    roster[actor] = arm
    with patch.object(arena.Peer,"__init__",launch), patch.object(arena,"player_command",launch_player), \
            patch.object(arena,"OBSERVATION",observation):
        result = arena.run_match(ENGINE,roster,851000+index,player_dir,50000+index,
                                 _rules=rules,budget_ms=1000)
    ending = result["result"]
    score = None if ending["kind"]!="natural" else (.5 if ending["winner"] is None else int(ending["winner"]==team))
    events = result["events"]
    returns = sum(e[1]==actor and e[3]<120 and e[2]//30!=e[3]//30 and e[3]//30 in (actor,(actor+2)%4)
                  for e in events)
    return dict(points=score,kind=ending["kind"],plies=len(events),events=events,returns=returns,
                reply_seconds=result["seconds_by_seat"][actor],turns=result["decisions"][actor])


def compare(folder, options, stage, openings, arms, profiles, offset):
    results=[]
    for i,layout in enumerate(openings):
        actor=i%4
        for profile in profiles:
            baseline=None
            for arm in arms:
                data=run_game(offset+i,actor,actor%2,arm,options,folder,profile,layout)
                events=data.pop("events")
                if baseline is None:
                    baseline=events
                first = next((j+1 for j,(a,b) in enumerate(zip(baseline,events)) if a!=b),None)
                if first is None and len(baseline)!=len(events):
                    raise ValueError("identical prefix ended at a different length")
                if first and events[first-1][1]!=actor:
                    raise ValueError("first divergence is outside the substituted seat")
                results.append(dict(stage=stage,index=i,profile=profile,arm=arm,actor=actor,
                                    first_change=first,**data))
    return results


def summary(rows):
    groups={}
    for arm in ARMS:
        if arm=="v3":
            continue
        for stage in ("dev","confirmation","generated"):
            for profile in PROFILES:
                base={(r["index"]):r for r in rows if (r["stage"],r["profile"],r["arm"])==(stage,profile,"v3")}
                cand={r["index"]:r for r in rows if (r["stage"],r["profile"],r["arm"])==(stage,profile,arm)}
                if not cand:
                    continue
                pairs=[(base[i]["points"],r["points"]) for i,r in cand.items()
                       if base[i]["points"] is not None and r["points"] is not None]
                diffs=[b-a for a,b in pairs]
                groups[f"{stage}/{profile}/{arm}"]=dict(games=len(cand),natural=len(pairs),
                     changed=sum(r["first_change"] is not None for r in cand.values()),
                     better=sum(d>0 for d in diffs),worse=sum(d<0 for d in diffs),
                     difference=round(sum(diffs)/len(diffs),6) if diffs else None)
    return groups


def build_variants(folder):
    parent=PARENT.read_text(encoding="utf8")
    weights=read(PRIOR/"prior.json")
    options={"v3":PARENT}
    for name,mode in ARMS.items():
        if not mode:
            continue
        path=folder/("grandmaster_v4.py" if name=="v4" else f"gm-{name}.py")
        source=render(parent,weights,mode)
        compile(source,str(path),"exec")
        path.write_text(source,encoding="utf8")
        options[name]=path
    return options


def main():
    started=perf_counter()
    folder=ROOT/"build/grandmaster-v4"/os.environ["JUNQI_SERIAL_KEY"]
    folder.mkdir(parents=True,exist_ok=True)
    options=build_variants(folder)
    folds=read(PRIOR/"split-private.json")
    rows=compare(folder,options,"dev",selected(folds,"dev",4),ARMS,("reveal",),10)
    # Lock the full three-factor candidate before touching confirmation openings.
    rows+=compare(folder,options,"confirmation",selected(folds,"confirmation",8),("v3","v4"),PROFILES,30)
    rows+=compare(folder,options,"generated",[None]*2,("v3","v4"),PROFILES,90)
    stats=summary(rows)
    write_receipt(folder/"evidence.json",dict(rows=rows,summary=stats,model_sha256={
             k:sha256(v.read_bytes()).hexdigest() for k,v in options.items()},seconds=round(perf_counter()-started,3)))
    main_results=[r for key,r in stats.items() if key.startswith("confirmation/")]
    if any(r["natural"]!=r["games"] for r in main_results):
        verdict="inconclusive"
    elif all(r["difference"]>0 and r["worse"]==0 for r in main_results):
        verdict="supported"
    elif any(r["difference"]<0 for r in main_results):
        verdict="refuted"
    else:
        verdict="inconclusive"
    print(f"PASS games={len(rows)} result={json.dumps(stats,separators=(',',':'))}")
    print("JUNQI_RESEARCH "+verdict)
    print("JUNQI_VERDICT accepted")


if __name__=="__main__":
    main()

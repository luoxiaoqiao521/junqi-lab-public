"""Check the single-seat development data boundary before enabling feedback exports."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from compare_qq_rules import ROOT, VC
from serial_worker import read, write_receipt

FIELDS = {"version","episode","actor","ply","quiet","visible_flags","seats","ranks","legal","events"}


def compile_fixture(folder):
    names=("core/board.cpp","core/layout.cpp","core/rules.cpp","core/state.cpp","tests/arena_development_turn.cpp")
    sources=" ".join(f'"{ROOT.as_posix()}/{n}"' for n in names)
    command=(f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 '
             f'{sources} /Fe:arena_development_turn.exe')
    subprocess.run(f'cmd.exe /d /s /c "{command}"',cwd=folder,check=True,timeout=80)


def ints(row, ranges):
    return isinstance(row,list) and len(row)==len(ranges) and all(
            type(n) is int and low<=n<=high for n,(low,high) in zip(row,ranges,strict=True))


def validate_development_card(card, cohort, recipient):
    if (cohort!="dev" or not isinstance(card,dict) or set(card)!=FIELDS or
            type(card["actor"]) is not int or card["actor"]!=recipient or not 0<=recipient<4):
        raise ValueError("card has a disallowed cohort, recipient or field")
    if not ints([card[k] for k in ("version","episode","actor","ply","quiet","visible_flags")],
                ((1,1),(1,2**31-1),(0,3),(0,3000),(0,3000),(0,15))):
        raise ValueError("invalid header")
    if not ints(card["seats"],[(-1,3)]*129) or not ints(card["ranks"],[(-1,11)]*129):
        raise ValueError("invalid observation arrays")
    for owner,rank in zip(card["seats"],card["ranks"],strict=True):
        if owner!=recipient and rank!=-1 and (owner<0 or rank!=0 or not (card["visible_flags"]&(1<<owner))):
            raise ValueError("another seat has a nonpublic rank")
    legal,events=card["legal"],card["events"]
    if (not isinstance(legal,list) or not 1<=len(legal)<=2500 or
            any(not ints(a,[(0,128)]*2) or a[0]==a[1] or card["seats"][a[0]]!=recipient for a in legal) or
            len({tuple(a) for a in legal})!=len(legal)):
        raise ValueError("invalid legal action rows")
    if not isinstance(events,list) or len(events)>min(8,card["ply"]):
        raise ValueError("invalid event window length")
    for n,e in enumerate(events,card["ply"]-len(events)+1):
        if not ints(e,[(n,n),(0,3),(0,128),(0,128),(0,3),(0,15),(0,15),(0,15)]):
            raise ValueError("invalid or nonpublic event fields")
    return {field:card[field] for field in sorted(FIELDS)}


def run(folder):
    task=subprocess.run([folder/"arena_development_turn.exe"],encoding="utf8",capture_output=True,timeout=8)
    if task.returncode:
        raise RuntimeError(task.stderr.strip() or "native safe-turn fixture failed")
    lines=task.stdout.splitlines()
    if len(lines)!=19 or lines[0]!=lines[1] or lines[1]==lines[2]:
        raise ValueError("hidden mutation or public mutation was not discriminated")
    cards=[validate_development_card(json.loads(line),"dev",0) for line in lines[:3]]
    sequence=[json.loads(line) for line in lines[3:]]
    if ([(r["episode"],r["ply"],len(r["events"])) for r in sequence] !=
            [(2,n,min(n,8)) for n in range(16)] or {r["actor"] for r in sequence}!={0,1,2,3}):
        raise ValueError("native sequence did not cover all seats and window boundaries")
    cards+= [validate_development_card(r,"dev",r["actor"]) for r in sequence]
    return cards


def malformed_controls(card):
    bad = [
        (dict(card,opponent_debug="hidden"),"dev",0),
        (dict(card,layout_seed=1),"dev",0),
        (dict(card,candidate_runtime={"other":{"nodes":100}}),"dev",0),
        (card,"val",0),
        (card,"hidden",0),
        (card,"dev",1),
    ]
    full=deepcopy(card)
    slot=next(i for i,seat in enumerate(card["seats"]) if seat==1)
    full["ranks"][slot]=11
    bad.append((full,"dev",0))
    future=deepcopy(card)
    future["events"][0][0]+=1
    bad.append((future,"dev",0))
    nested=deepcopy(card)
    nested["events"][0].append({"other_view":"private"})
    bad.append((nested,"dev",0))
    for row,cohort,actor in bad:
        try:
            validate_development_card(row,cohort,actor)
        except ValueError:
            continue
        raise ValueError("negative export control was accepted")
    return len(bad)


def main(audit):
    start=perf_counter()
    folder=ROOT/"build/arena-development-turn"/os.environ["JUNQI_SERIAL_KEY"]
    folder.mkdir(parents=True,exist_ok=True)
    if not audit:
        compile_fixture(folder)
    engine=hashlib.sha256((folder/"arena_development_turn.exe").read_bytes()).hexdigest()
    cards=run(folder)
    test_count=malformed_controls(cards[0])
    receipt=dict(engine=engine, controls_rejected=test_count,cards=cards)
    if audit and read(folder/"controls.json")["evidence"]!=receipt:
        raise ValueError("fixture rerun did not reproduce byte-for-byte")
    out=folder/("audit.json" if audit else "controls.json")
    write_receipt(out,dict(evidence=receipt,seconds=round(perf_counter()-start,3)))
    print(f"PASS same hidden-view card; separate public mutation; rejected={test_count}")
    if audit:
        print("JUNQI_RESEARCH supported")
    print("JUNQI_VERDICT accepted")


if __name__=="__main__":
    arguments=sys.argv[1:]
    if arguments not in ([],["audit"]): raise ValueError("expected no argument or audit")
    main(bool(arguments))

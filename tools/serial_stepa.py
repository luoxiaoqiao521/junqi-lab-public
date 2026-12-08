"""One serial, frozen Step A stage. Match results and complete fork matrices stay local."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter

from arena_runner import Peer
from compare_qq_rules import VC
from serial_public_full_continuation import serve_continuation
from serial_public_teacher_replies import PLAYER
from serial_wave1_policy import CANDIDATE
from serial_worker import ROOT, read, write_receipt
from wave11_experiment import BASE, PRIOR, PROFILES, digest, verify

WORK=ROOT/"build/stepa-draw-v3"
ARCHIVE=ROOT/"build/wave11a/pilot"
TRIAL=WORK/"opaque-transport"
EXE=WORK/"stepa.exe"
V3="3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad"


def checked():
    verify()
    assert digest(PLAYER)==V3
    return {str(p.relative_to(ROOT)):digest(p) for p in (BASE,PRIOR,CANDIDATE,PLAYER,*PROFILES.values(),
                  ROOT/"tests/stepa_forks.h",ROOT/"tests/stepa_trial.cpp",ROOT/"ops/research-plans/step-a-draw-and-v3.md")}


def build(folder):
    folder.mkdir(parents=True,exist_ok=True)
    sources=("core/board.cpp","core/rules.cpp","core/layout.cpp","core/state.cpp","tests/stepa_trial.cpp")
    files=" ".join(f'"{ROOT.as_posix()}/{name}"' for name in sources)
    cmd=f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {files} /Fe:stepa.exe'
    subprocess.run(f'cmd.exe /d /s /c "{cmd}"',cwd=folder,timeout=90,check=True)
    seal=dict(inputs=checked(),binary=digest(folder/"stepa.exe"))
    write_receipt(folder/"seal.json",seal)


def command(mode,rule,seed,team,arm,folder=WORK):
    return [str(x) for x in (folder/"stepa.exe",mode,PROFILES[rule],BASE,PRIOR,CANDIDATE,seed,team,arm)]


def audit(rule,index):
    for p in sorted(ARCHIVE.glob(f"{rule}-{1102000+index}-*-a2.json")):
        old=read(p)
        if old["score"]!=1:
            continue
        key=old["identity"]
        dest=WORK/("roots-"+p.name)
        if dest.exists():
            assert read(dest)["source"]==digest(p)
            continue
        start=perf_counter()
        cmd=command("audit",rule,key["seed"],key["team"],2)
        run=subprocess.run(cmd,capture_output=True,text=True,timeout=170,check=True)
        *roots,tail=[json.loads(s) for s in run.stdout.splitlines()]
        assert all(tail[k]==old[k] for k in ("trace","opening","score","plies"))
        assert len(roots)<=2 and len(set(r["scheduled"] for r in roots))==len(roots)
        for r in roots:
            played=r["actions"][r["chosen"]]
            assert played["in_k"] and sum(a["in_k"] for a in r["actions"])==min(3,len(r["actions"]))
        write_receipt(dest,dict(profile=rule,team=key["team"],seed=key["seed"],source=digest(p),
                    roots=roots,replay=tail,seconds=perf_counter()-start))


def anchor(rule,lo,hi):
    for seed in range(1112200+lo,1112200+hi):
        for arm in (0,2):
            for team in range(2):
                dest=TRIAL/f"anchor-{rule}-{seed}-{team}-{arm}.json"
                if dest.exists():
                    assert read(dest)["binary"]==digest(TRIAL/"stepa.exe")
                    continue
                root=perf_counter()
                ref=Peer(command("anchor",rule,seed,team,arm,TRIAL),TRIAL)
                rec=dict(profile=rule,seed=seed,team=team,arm=arm,binary=digest(TRIAL/"stepa.exe"))
                try:
                    row,times=serve_continuation(ref,TRIAL,1,False,False,expected_recipients={team^1,team^3})
                    assert ref.process.wait(timeout=5)==0
                    rec.update(row,v3_max_seconds=max(times,default=0),technical=False)
                except Exception as exc:
                    rec.update(technical=True,fault=type(exc).__name__,score=-1)
                finally:
                    ref.close()
                rec["seconds"]=perf_counter()-root
                write_receipt(dest,rec)
                if rec["technical"]:
                    raise ValueError(f"technical failure on {dest.name}: {rec['fault']}")


def run(stage):
    if stage in ("build","blind-build"):
        return build(TRIAL if stage=="blind-build" else WORK)
    if stage.startswith("regression"):
        from serial_wave4_v5 import isolated_check
        return isolated_check(WORK,stage)
    folder=TRIAL if stage.startswith("anchor-") or stage=="review" else WORK
    seal=read(folder/"seal.json")
    assert seal["inputs"]==checked() and seal["binary"]==digest(folder/"stepa.exe")
    if stage.startswith("roots-"):
        _,rule,lo,hi=stage.split("-")
        for i in range(int(lo),int(hi)):
            audit(rule,i)
    elif stage.startswith("anchor-"):
        _,rule,lo,hi=stage.split("-")
        anchor(rule,int(lo),int(hi))
    elif stage=="review":
        from stepa_scorecard import summarize
        summarize()
    else:
        raise ValueError(stage)


if __name__=="__main__":
    folder=ROOT/"build/serial"/os.environ["JUNQI_SERIAL_KEY"]
    stage,=[r["stage"] for p in folder.glob("[0-9].json") if (r:=read(p))["status"]=="running"]
    run(stage)
    print("JUNQI_RESEARCH inconclusive")
    print("JUNQI_VERDICT accepted")

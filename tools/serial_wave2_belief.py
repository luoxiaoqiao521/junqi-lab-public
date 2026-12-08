"""Recollect trusted belief labels on the authorized fit openings and validate on new families."""
from collections import Counter
from hashlib import sha256
import json
from math import isfinite
import os
from shutil import copyfile, copytree
from statistics import mean
import subprocess
from time import perf_counter

from arena_runner import Peer
from serial_compact_public_value import FROZEN
from serial_public_full_continuation import serve_continuation
from serial_public_value_calibration import paired_interval
from serial_wave1_policy import RULES, build, generate
from serial_wave2_value_gate import WAVE1
from serial_worker import ROOT, read, write_receipt
from task_scope import load_task

PRIOR = ROOT/"build/real-formation-prior/prepare-real-formation-prior-for-grandmaster-v4-c82d47876c8155c1dc26/prior.json"
HOLD = 16
RECOVERY = "resume-wave2-belief-held-score"
BLOCKED_FIT = ROOT/"build/wave2-belief/fit-wave2-public-belief-55457d0be16b5df9673c"


def plan():
    return [(row,seat) for row in read(FROZEN/"fit-list.json") for seat in range(4)]


def fit_conditions(table,first):
    if first==table%4:
        episode=1+table*4
        sample=FROZEN/"fit"/f"{table:02d}-collect.json"
        return episode,910799+table*4,read(sample)
    episode=500+table*4+first
    sample=WAVE1/"expanded"/f"{table:02d}-{first}.json"
    return episode,911806+episode,read(sample)


def collect(folder,row,first,hold):
    table=row["table"]
    if hold:
        episode,seed,expected=9000+table,912264+table,None
        opening=folder/"hold-layouts"/f"{table}.txt"
        out=folder/"hold"/f"{table:02d}"
    else:
        episode,seed,expected=fit_conditions(table,first)
        opening=FROZEN/"fit"/f"{table:02d}.txt"
        out=folder/"fit"/f"{table:02d}-{first}"
    args=[folder/"policy.exe","collect-belief",RULES,opening,str(episode),str(first),"0",str(seed),
          out.with_suffix(".bin")]
    peer=Peer(args,folder)
    try:
        rec,_ = serve_continuation(peer,folder/"players",episode,False,False,expected_recipients={0,1,2,3})
        if peer.process.wait(timeout=3):
            raise ValueError("belief referee failed clean close")
        if expected and any(rec[field]!=expected[field] for field in ("plies","result","external_turns")):
            raise ValueError("trusted label game diverged from the frozen authorized fixture")
    finally:
        peer.close()
    write_receipt(out.with_suffix(".json"),dict(row,first=first,plies=rec["plies"],result=rec["result"]))


def lock_held(folder):
    rows=[dict(group=i,table=i) for i in range(HOLD)]
    generate(folder,folder/"hold-layouts",912262,rows)
    def hashes(source):
        return {sha256(" ".join(p.read_text(encoding="ascii").split()).encode()).hexdigest()
                for p in source.glob("*.txt")}
    earlier=[FROZEN/"fit",FROZEN/"dev"]
    for name in read(ROOT/"ops/serial.json")["inputs"]:
        if name.startswith("build/wave2-value-gate/") and name.endswith("/locked-openings.json"):
            earlier.append((ROOT/name).parent/"new-layouts")
    active=hashes(folder/"hold-layouts")
    if len(active)!=HOLD or any(active&hashes(p) for p in earlier):
        raise ValueError("belief held layouts reused a table")
    write_receipt(folder/"held-plan.json",dict(rows=rows,seed=912262,
                  digest=sha256("".join(sorted(active)).encode()).hexdigest()))


def native(folder,*args):
    result=subprocess.run([folder/"policy.exe",args[0],RULES,*args[1:]],cwd=folder,capture_output=True,
                          check=True,timeout=100,text=True)
    return json.loads(result.stdout)

def materialize_prior(folder):
    source=read(PRIOR)
    slots,weights=source["slots"],source["weights"]
    if len(slots)!=25 or len(set(slots))!=25 or len(weights)!=25:
        raise ValueError("invalid frozen prior dimensions")
    board=[[1.]*12 for _ in range(30)]
    for slot,row in zip(slots,weights,strict=True):
        if not 0<=slot<30 or len(row)!=12 or any(not isfinite(v) or not .55<=v<=1.8 for v in row):
            raise ValueError("invalid frozen prior value")
        board[slot]=row
    path=folder/"prior.txt"
    path.write_text("".join(" ".join(str(v) for v in row)+"\n" for row in board),encoding="ascii")
    return path


def held_score(folder, model, training, fitted_games):
    prior=materialize_prior(folder)
    scores=[]
    for row in read(folder/"held-plan.json")["rows"]:
        stem=folder/"hold"/f"{row['table']:02d}"
        if not stem.with_suffix(".json").is_file():
            collect(folder,row,row["table"]%4,True)
        scores.append(native(folder,"score-belief",stem.with_suffix(".bin"),model,prior))
    nll={k:mean(x[k] for x in scores) for k in ("nll","uniform_nll","inventory_prior_nll")}
    comparison={}
    for base in ("uniform_nll","inventory_prior_nll"):
        deltas=[r[base]-r["nll"] for r in scores]
        comparison[base]=dict(improvement=mean(deltas),interval=paired_interval(deltas))
    passed=all(c["improvement"]>0 and c["interval"][0]>0 for c in comparison.values()) and (
        training["bitwise_isolation_cases"]==16)
    verdict="supported" if passed else "inconclusive"
    evidence=dict(training=training,nll=nll,comparisons=comparison,held_families=HOLD,
                  held_enemy_labels=sum(r["enemy_labels"] for r in scores),
                  fitted_games=fitted_games,model_sha256=sha256(model.read_bytes()).hexdigest(),
                  held_scores=scores,verdict=verdict)
    write_receipt(folder/"evidence.json",evidence)
    print("JUNQI_RESEARCH "+verdict)


def assess(folder):
    manifest=folder/"fit-manifest.txt"
    data=plan()
    manifest.write_text("".join(f'{r["group"]} {json.dumps((folder/"fit"/f"{r["table"]:02d}-{s}.bin").as_posix())}\n'
                               for r,s in data),encoding="utf8")
    model=folder/"belief.bin"
    training=native(folder,"train-belief",manifest,model)
    held_score(folder,model,training,len(data))


def recover(folder):
    build(folder)
    copytree(BLOCKED_FIT/"hold-layouts",folder/"hold-layouts")
    for path in (BLOCKED_FIT/"hold").glob("00.*"):
        copyfile(path,folder/"hold"/path.name)
    copyfile(BLOCKED_FIT/"held-plan.json",folder/"held-plan.json")
    model=folder/"belief.bin"
    copyfile(BLOCKED_FIT/"belief.bin",model)
    training=native(folder,"audit-belief",model)
    sizes=[p.stat().st_size-24 for p in (BLOCKED_FIT/"fit").glob("*.bin")]
    if len(sizes)!=160 or any(n<=0 or n%216 for n in sizes):
        raise ValueError("frozen belief fit label format or coverage differs")
    training.update(labels=sum(sizes)//216,updates=2048,frozen_recovery=True)
    held_score(folder,model,training,len(sizes))


def main():
    began=perf_counter()
    folder=ROOT/"build/wave2-belief"/os.environ["JUNQI_SERIAL_KEY"]
    folder.mkdir(parents=True,exist_ok=True)
    for name in ("fit","hold","players"):
        (folder/name).mkdir(exist_ok=True)
    if load_task(ROOT)["id"]==RECOVERY:
        recover(folder)
        print("JUNQI_VERDICT accepted")
        return
    stage=next(i for i in range(5) if not (folder/f"phase-{i}.json").exists())
    if stage==0:
        build(folder)
        lock_held(folder)
    if stage<4:
        for row,first in plan()[stage*40:stage*40+40]:
            collect(folder,row,first,False)
    else:
        assess(folder)
    write_receipt(folder/f"phase-{stage}.json",dict(seconds=perf_counter()-began))
    print(f"PASS Wave 2 belief stage {stage+1}")
    print("JUNQI_VERDICT accepted")


if __name__=="__main__":
    main()

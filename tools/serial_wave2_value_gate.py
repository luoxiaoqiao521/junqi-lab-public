"""Evaluate the frozen compact value model on two preregistered public panels."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import groupby
import json
import os
from statistics import mean
import subprocess
from time import perf_counter

from arena_runner import Peer, PeerFault
from serial_compact_public_value import FROZEN, RULES, compile_native
from serial_public_full_continuation import serve_continuation
from serial_public_value_calibration import paired_interval
from serial_worker import ROOT, read, write_receipt

WAVE1 = ROOT/"build/compact-public-value/fit-compact-public-value-wave1-9392b943bd79c1f6e707"
MODEL = WAVE1/"compact.bin"
GEN = ROOT/"build/wave1-policy/wave1-policy-context-generalization-6001faee0a750c5de647/policy.exe"
OBSERVATION = ROOT/"config/observation.json"
PANEL_SEED = 912201
PANEL2_COUNT = 32


def select_games():
    original = read(FROZEN/"dev-list.json")
    assert len(original)==9 and len({r["group"] for r in original})==8
    replication = [dict(r, first=seat) for r in original for seat in range(4)
                   if seat!=r["table"]%4]
    novel = [dict(group=n, table=n, first=n % 4) for n in range(PANEL2_COUNT)]
    return original, replication, novel


def prepare(folder):
    compile_native(folder)
    layout = folder/"new-layouts"
    layout.mkdir(exist_ok=True)
    subprocess.run([GEN,"generate-fit",RULES,layout,str(PANEL_SEED),str(PANEL2_COUNT)],text=True,
                   input=" ".join(map(str,range(PANEL2_COUNT))),check=True,timeout=20)
    signatures = lambda path: {sha256(" ".join(p.read_text(encoding="ascii").split()).encode()).hexdigest()
                               for p in path.glob("*.txt")}
    current = signatures(layout)
    earlier = [FROZEN/"fit",FROZEN/"dev", GEN.parent/"route-partner-layouts",GEN.parent/"reveal-layouts",
               ROOT/"build/wave1-policy/wave1-policy-training-layout-ablation-8f009e939748e620d6a3/generated-fit"]
    if len(current)!=PANEL2_COUNT or any(current & signatures(path) for path in earlier):
        raise ValueError("new value panel duplicated an existing opening")
    write_receipt(folder/"locked-openings.json",dict(count=len(current),generator_seed=PANEL_SEED,
                  identity=sha256("".join(sorted(current)).encode()).hexdigest()))


def collect(folder, index, panel):
    table, first = index["table"], index["first"]
    episode = 1000+panel*1000+table*4+first
    source = ((FROZEN/"dev"/f"{table:02d}.txt") if panel==1 else (folder/"new-layouts"/f"{table}.txt"))
    dest = folder/f"panel{panel}"/f"{table:02d}-{first}"
    args = [FROZEN/"m1.exe","collect",RULES,source,str(episode),str(first),"0",str(912233+episode),dest.with_suffix(".bin")]
    peer = Peer(args, folder)
    try:
        row,_ = serve_continuation(peer,folder/"players",episode,False,False,expected_recipients={0,1,2,3})
        if peer.process.wait(timeout=3):
            raise ValueError("frozen referee failed clean close")
    except (OSError, ValueError, PeerFault, subprocess.SubprocessError) as error:
        write_receipt(dest.with_suffix(".json"),dict(index,error=type(error).__name__))
        raise RuntimeError(f"technical failure in panel {panel} table {table} first {first}") from None
    finally:
        peer.close()
    write_receipt(dest.with_suffix(".json"),dict(index,plies=row["plies"],result=row["result"]))


def slots(folder, original, replication, novel):
    for row in original:
        stem = FROZEN/"dev"/f"{row['table']:02d}"
        yield 1,row["group"],stem.with_suffix(".bin"),read(stem.with_name(stem.name+"-collect.json"))
    for panel, games in ((1,replication),(2,novel)):
        for row in games:
            stem = folder/f"panel{panel}"/f"{row['table']:02d}-{row['first']}"
            yield panel,row["group"],stem.with_suffix(".bin"),read(stem.with_suffix(".json"))


def scored(folder, path, outcome):
    run = subprocess.run([folder/"compact.exe","forecasts",RULES,path,MODEL,str(outcome)],
                         cwd=folder,capture_output=True,text=True,check=True,timeout=20)
    rows=json.loads(run.stdout)
    if (not rows or abs(sum(r[2] for r in rows)-1)>1e-6
            or any(not 0<=p<=1 or y not in (0,.5,1) or not 0<w<=1 for p,y,w in rows)):
        raise ValueError("invalid compact forecast row")
    return rows


def auc(rows):
    sorted_rows = sorted((r for r in rows if r[1] != .5),key=lambda r:r[0])
    negatives = positives = count = 0.
    for _, ties in groupby(sorted_rows,key=lambda r:r[0]):
        p = n = 0.
        for _, target, weight in ties:
            p += weight*target
            n += weight*(1-target)
        count += p*(negatives+n/2)
        negatives += n
        positives += p
    return count/(negatives*positives) if positives and negatives else None


def brier_components(rows):
    weight=sum(r[2] for r in rows)
    target=sum(y*w for _,y,w in rows)/weight
    bins = [[0.,0.,0.] for _ in range(10)]
    for p,y,w in rows:
        b=bins[min(9,int(p*10))]
        b[0]+=w
        b[1]+=w*p
        b[2]+=w*y
    mse=sum(w*(p-y)**2 for p,y,w in rows)/weight
    reliability=sum(w*(p/w-y/w)**2 for w,p,y in bins if w)/weight
    resolution=sum(w*(y/w-target)**2 for w,_,y in bins if w)/weight
    uncertainty=sum(w*(y-target)**2 for _,y,w in rows)/weight
    return dict(mse=mse, reliability=reliability,resolution=resolution,uncertainty=uncertainty,
                residual=mse-(reliability-resolution+uncertainty),
                bins=[dict(weight=w/weight,predicted=p/w,observed=y/w) if w else None for w,p,y in bins])


def summarize(outcomes, by_family, prior):
    games = sum(outcomes.values())
    complete = sum(outcomes[x] for x in (1,2,3))
    if not by_family:
        return dict(games=games,natural=0,natural_coverage=0.,families=0,outcomes=outcomes,passed=False)
    comparisons = {}
    for key,baseline in (("constant_0_5",.5),("fit_table_mean",prior)):
        delta = [mean(sum(w*((baseline-y)**2-(p-y)**2) for p,y,w in g) for g in tables)
                 for tables in by_family.values()]
        baseline_mse = mean(mean(sum(w*(baseline-y)**2 for _,y,w in g) for g in tables)
                            for tables in by_family.values())
        comparisons[key]=dict(baseline_mse=baseline_mse,improvement=mean(delta),interval=paired_interval(delta))
    rows=[(p,y,w/len(tables)) for tables in by_family.values() for g in tables for p,y,w in g]
    stats=dict(games=games,natural=complete,natural_coverage=complete/games,families=len(by_family),
               outcomes=outcomes,brier=brier_components(rows),auc_decisive=auc(rows),comparisons=comparisons,
               rows=len(rows))
    stats["passed"]=stats["natural_coverage"]>=.9 and all(
         r["improvement"]>=.015 and r["interval"][0]>0 for r in comparisons.values())
    return stats


def assess(folder, selection):
    rows={1:defaultdict(list),2:defaultdict(list)}
    counters={1:Counter(),2:Counter()}
    old_rows=defaultdict(list)
    old_outcomes=Counter()
    for panel,group,samples,receipt in slots(folder,*selection):
        result=receipt["result"]
        counters[panel][result]+=1
        if result not in (1,2,3):
            continue
        item=scored(folder,samples,result)
        rows[panel][group].append(item)
        if samples.parent==FROZEN/"dev":
            old_rows[group].append(item)
            old_outcomes[result]+=1
    prior=read(WAVE1/"training.json")["fit_mean"]
    anchor=summarize(old_outcomes,old_rows,prior)
    if abs(anchor["brier"]["mse"]-read(WAVE1/"evidence.json")["mse"]["mse"])>1e-8:
        raise ValueError("frozen value scoring differs on the nine Wave 1 anchors")
    p1,p2=(summarize(counters[p],rows[p],prior) for p in (1,2))
    passed=p1["natural_coverage"]>=.9 and p2["passed"]
    verdict="supported" if passed else "inconclusive"
    result=dict(panel1=p1,panel2=p2,frozen_anchor_mse=anchor["brier"]["mse"],
                model_sha256=sha256(MODEL.read_bytes()).hexdigest(),technical_failures=0,
                primary_openings=read(folder/"locked-openings.json"),verdict=verdict,
                model_frozen=True,temperature=read(WAVE1/"training.json")["temperature"])
    write_receipt(folder/"evidence.json",result)
    print("JUNQI_RESEARCH "+verdict)


def main():
    began=perf_counter()
    folder=ROOT/"build/wave2-value-gate"/os.environ["JUNQI_SERIAL_KEY"]
    folder.mkdir(parents=True,exist_ok=True)
    for name in ("panel1","panel2","players"):
        (folder/name).mkdir(exist_ok=True)
    stage=next(i for i in range(4) if not (folder/f"phase-{i}.json").exists())
    selection=select_games()
    if stage==0:
        prepare(folder)
        for row in selection[1]:
            collect(folder,row,1)
    elif stage<3:
        for row in selection[2][(stage-1)*16:stage*16]:
            collect(folder,row,2)
    else:
        assess(folder,selection)
    write_receipt(folder/f"phase-{stage}.json",dict(seconds=perf_counter()-began))
    print(f"PASS Wave 2A value gate stage {stage+1}")
    print("JUNQI_VERDICT accepted")


if __name__=="__main__":
    main()

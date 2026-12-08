"""Run one stage of frozen policy ablations or cross-context evaluation."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from statistics import mean
import subprocess
from time import perf_counter

from arena_runner import Peer
from compare_qq_rules import VC
from serial_m1_combination import BASELINE, RULES
from serial_compact_public_value import FROZEN
from serial_public_full_continuation import serve_continuation
from serial_public_value_calibration import paired_interval
from serial_worker import ROOT, read, write_receipt
from task_scope import load_task

CANDIDATE = FROZEN/"candidate.bin"
REVEAL = ROOT/"config/ruleset-selfplay-reveal.json"
KERNEL = "wave1-policy-kernel-ablation"
DATA = "wave1-policy-training-layout-ablation"
TRANSFER = "wave1-policy-context-generalization"
VARIANTS = ("sgd","narrow","cross")


def build(folder):
    source = ("core/board.cpp","core/layout.cpp","core/rules.cpp","core/state.cpp","tests/m1_prototype.cpp")
    files = " ".join(f'"{ROOT.as_posix()}/{path}"' for path in source)
    cmd = f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {files} /Fe:policy.exe'
    subprocess.run(f'cmd.exe /d /s /c "{cmd}"', cwd=folder, check=True, timeout=90)


def run_game(folder, opening, mode, model, table, focal, context="dark"):
    first = table % 4
    episode = 1+table*4+focal
    base = 910799 if mode=="collect" else 910800
    seed = (base if context=="dark" else 911824)+table*4+focal
    rule_profile = REVEAL if context=="reveal" else RULES
    command = [folder/"policy.exe", mode, rule_profile, opening, str(episode), str(first), str(focal), str(seed), model]
    recipients = {0,1,2,3} if mode=="collect" else {focal ^ 1,focal ^ 2}
    if context!="dark":
        command += [RULES, context]
    if context=="route-partner":
        recipients = {focal ^ 1}
    peer = Peer(command, folder)
    try:
        row, _ = serve_continuation(peer, folder/"players", episode, False, False,
                                           expected_recipients=recipients)
        if peer.process.wait(timeout=3):
            raise ValueError("policy study referee failed clean close")
    finally:
        peer.close()
    return {k:row[k] for k in ("score","result","plies","first_focal","external_turns")}


def native(folder, *args):
    run = subprocess.run([folder/"policy.exe", args[0], RULES, *args[1:]], cwd=folder, capture_output=True,
                         text=True, check=True, timeout=90)
    return json.loads(run.stdout)


def fit_model(folder, variant, manifest):
    path = folder/(variant+".bin")
    stats = native(folder,"train-policy",manifest,path,variant,CANDIDATE)
    stats["model_sha256"] = sha256(path.read_bytes()).hexdigest()
    write_receipt(folder/(variant+"-fit.json"),stats)


def replay_study_reference(folder):
    for table, focal in ((0,0),(8,3)):
        name = f"{table:02d}"
        current = run_game(folder,FROZEN/"dev"/(name+".txt"),"new",CANDIDATE,table,focal)
        frozen = read(FROZEN/"dev"/f"{name}-{focal}.new.json")
        if any(current[k]!=frozen[k] for k in current):
            raise ValueError("new referee did not reproduce the frozen M1 control")
    write_receipt(folder/"reference.json",dict(reproduced_game_summaries=2))


def ablate(folder, variant, indices):
    out = folder/variant
    out.mkdir(exist_ok=True)
    for index in indices:
        group, table = index["group"], index["table"]
        name = f"{table:02d}"
        for focal in range(4):
            play = run_game(folder,FROZEN/"dev"/(name+".txt"),"ablation",folder/(variant+".bin"),table,focal)
            ref = read(FROZEN/"dev"/f"{name}-{focal}.new.json")
            write_receipt(out/f"{name}-{focal}.json",dict(group=group, frozen=ref["score"], altered=play["score"],
                changed_opening=play["first_focal"]!=ref["first_focal"], altered_plies=play["plies"]))


def summarize(out, expected=36):
    rows = [read(p) for p in sorted(out.glob("*.json"))]
    assert len(rows)==expected
    result = [r for r in rows if min(r["frozen"],r["altered"])>=0]
    def groups(available, metric):
        by_family = defaultdict(list)
        for r in available:
            by_family[r["group"]].append(metric(r))
        return [mean(v) for v in by_family.values()]
    effect = groups(result,lambda r:(r["frozen"]-r["altered"])*.5)
    worst = groups(rows,lambda r:max(0,r["frozen"])*.5-(r["altered"]*.5 if r["altered"]>=0 else 1))
    best = groups(rows,lambda r:(r["frozen"]*.5 if r["frozen"]>=0 else 1)-max(0,r["altered"])*.5)
    return dict(natural_pairs=len(result), total_pairs=len(rows), families=len(effect),
                delta=mean(effect) if effect else None, ci=paired_interval(effect) if effect else None,
                missing_bounds=[mean(worst),mean(best)], pessimistic_ci=paired_interval(worst),
                frozen_outcomes=Counter(r["frozen"] for r in rows), altered_outcomes=Counter(r["altered"] for r in rows),
                changed_opening=sum(r["changed_opening"] for r in rows), technical=0)


def finish(folder, variants):
    cases = {variant:summarize(folder/variant) for variant in variants}
    directions = {}
    for name, row in cases.items():
        direction = "inconclusive"
        if row["natural_pairs"]>=33 and row["ci"]:
            if row["ci"][0]>0 and row["pessimistic_ci"][0]>0:
                direction = "supported"
            elif row["ci"][1]<0 and row["missing_bounds"][1]<0:
                direction = "refuted"
        directions[name] = direction
    status = "supported" if set(directions.values())=={"supported"} else (
        "refuted" if "refuted" in directions.values() else "inconclusive")
    result = dict(variants=cases, directions=directions, verdict=status)
    for variant in variants:
        path = folder/(variant+"-fit.json")
        if path.is_file():
            result.setdefault("training",{})[variant]=read(path)
    for path in ("generated-coverage.json","reference.json"):
        if (folder/path).is_file():
            result[path.removesuffix(".json")]=read(folder/path)
    write_receipt(folder/"evidence.json",result)
    print("JUNQI_RESEARCH "+status)


def generated(folder, stage):
    source = folder/"generated-fit"
    rows = read(FROZEN/"fit-list.json")
    if stage==0:
        source.mkdir(exist_ok=True)
        generate(folder,source,911820,rows)
        replay_study_reference(folder)
    if stage<2:
        for row in rows[stage*20:stage*20+20]:
            table = row["table"]
            report = run_game(folder,source/f"{table}.txt","collect",source/f"{table}.bin",table,0)
            write_receipt(source/f"{table}.json",report)
    else:
        if stage==2:
            manifest = folder/"generated-manifest.txt"
            outcomes = Counter()
            with manifest.open("w",encoding="utf8") as file:
                for row in rows:
                    table = row["table"]
                    result = read(source/f"{table}.json")["result"]
                    outcomes[result]+=1
                    file.write(f'{row["group"]} {result} {json.dumps((source/f"{table}.bin").as_posix())}\n')
            write_receipt(folder/"generated-coverage.json",dict(tables=len(rows),families=len({r["group"] for r in rows}),
                          outcomes=outcomes, true_fit_outcomes=read(FROZEN/"evidence.json")["fit_teacher_outcomes"]))
            fit_model(folder,"generated",manifest)
        dev=read(FROZEN/"dev-list.json")
        ablate(folder,"generated",dev[:4] if stage==2 else dev[4:])
        if stage==3:
            finish(folder,["generated"])


def generate(folder,source,seed,rows):
    if not source.is_dir():
        source.mkdir()
    proc = subprocess.run([folder/"policy.exe","generate-fit",RULES,source,str(seed),str(len(rows))],
                  input=" ".join(str(r["group"]) for r in rows),text=True,check=True,timeout=20)
    assert proc.returncode==0


def transfer(folder,stage):
    context = ("route-partner","reveal")[stage//2]
    data = folder/(context+"-layouts")
    out = folder/context
    selectors = [dict(group=i,table=i) for i in range(9)]
    if stage%2==0:
        out.mkdir(exist_ok=True)
        generate(folder,data,911821+stage//2,selectors)
        verify_transfer_openings(folder,data)
    for index in selectors[:4] if stage%2==0 else selectors[4:]:
        table = index["table"]
        for focal in range(4):
            opening = data/f"{table}.txt"
            old = run_game(folder,opening,"old",BASELINE,table,focal,context)
            new = run_game(folder,opening,"new",CANDIDATE,table,focal,context)
            write_receipt(out/f"{table}-{focal}.json",dict(group=index["group"],frozen=new["score"],altered=old["score"],
                              changed_opening=old["first_focal"]!=new["first_focal"]))
    if stage==3:
        finish(folder,["route-partner","reveal"])


def verify_transfer_openings(folder,data):
    used = [FROZEN/"fit",FROZEN/"dev"]
    if data.name=="reveal-layouts":
        used.append(folder/"route-partner-layouts")
    def signatures(source):
        return {sha256(p.read_bytes().strip()).hexdigest() for p in source.glob("*.txt")}
    prior=set().union(*(signatures(p) for p in used))
    if len(signatures(data))!=9 or signatures(data)&prior:
        raise ValueError("policy transfer has duplicate serialized openings")


def main():
    started = perf_counter()
    plan = load_task(ROOT)["id"]
    folder = ROOT/"build/wave1-policy"/os.environ["JUNQI_SERIAL_KEY"]
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"players").mkdir(exist_ok=True)
    stage = next(i for i in range(4) if not (folder/f"phase-{i}.json").is_file())
    if stage==0:
        build(folder)
    if plan==KERNEL:
        if stage==0:
            manifest = FROZEN/"fit-manifest.txt"
            for arm in ("full",*VARIANTS):
                fit_model(folder,arm,manifest)
            replay_study_reference(folder)
        else:
            ablate(folder,VARIANTS[stage-1],read(FROZEN/"dev-list.json"))
            if stage==3:
                finish(folder,VARIANTS)
    elif plan==DATA:
        generated(folder,stage)
    elif plan==TRANSFER:
        transfer(folder,stage)
    else:
        raise ValueError("unknown Wave 1 policy study")
    write_receipt(folder/f"phase-{stage}.json",dict(seconds=perf_counter()-started))
    print(f"PASS {plan} stage {stage+1}")
    print("JUNQI_VERDICT accepted")


if __name__=="__main__":
    main()

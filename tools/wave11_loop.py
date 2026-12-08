"""Two frozen-code attempts. Only the single atomic ledger advances the research parent."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
import shutil
import math
import struct
import tempfile
import time

from wave11_experiment import (BASE, PRIOR, PROFILES, ROOT, SEEDS, WORK, digest, game, native,
                               paired, read, verify, write_receipt)


class Interruption(Exception):
    pass


def check_running(folder):
    if (folder / "STOP").exists():
        raise InterruptedError("STOP requested; previous parent retained")


def source_seal():
    scripts = ["wave11_loop.py", "wave11_experiment.py", "serial_wave11a.py"]
    return dict(freeze=digest(WORK/"freeze.json"), sources={f:digest(ROOT/"tools"/f) for f in scripts},
                three_arm=digest(WORK/"pilot.json"))


def init_ledger(folder):
    path = folder / "registry.json"
    if not path.exists():
        write_receipt(path, dict(parent=str(BASE), sha=digest(BASE), history=[], seal=source_seal()))
    state = read(path)
    if state["seal"] != source_seal() or digest(Path(state["parent"])) != state["sha"]:
        raise ValueError("frozen code, controls or parent fingerprint changed")
    return state


def eligible(result):
    return (result["coverage"] >= .9 and result["points"] is not None and result["points"] >= 5
            and result["ci"] is not None and result["ci"][0] > 0)


def validate_export(path):
    raw=path.read_bytes()
    if len(raw)!=BASE.stat().st_size or raw[:8]!=b"JQW11A01" or (len(raw)-8)%4:
        raise ValueError("invalid research model format")
    if not all(math.isfinite(v) for (v,) in struct.iter_unpack("=f",raw[8:])):
        raise ValueError("nonfinite weights")


def commit_gate(folder, attempt, candidate, comparisons, pilot, faults=0):
    check_running(folder)
    validate_export(candidate)
    state = init_ledger(folder)
    if len(state["history"]) >= attempt:
        record = state["history"][attempt-1]
        if record["candidate_sha"] != digest(candidate):
            raise ValueError("completed attempt was replayed with a different export")
        return record
    if len(state["history"]) != attempt-1:
        raise ValueError("invalid predecessor")
    clear = all(eligible(comparisons[p]) for p in PROFILES)
    clear_search = all(eligible(pilot[p][c]) for p in PROFILES for c in ("learn_vs_bare","learn_vs_constant"))
    accept = bool(clear and clear_search and faults==0)
    record = dict(attempt=attempt, parent_sha=state["sha"], candidate_sha=digest(candidate),
                  accepted=accept, direct_gate=clear, search_gate=clear_search, faults=faults, comparisons=comparisons)
    if accept:
        state.update(parent=str(candidate),sha=digest(candidate))
    state["history"].append(record)
    write_receipt(folder/"registry.json",state)
    return record


def fit_export(out, parent, rows):
    candidate = out/"candidate.bin"
    marker = out/"export.json"
    # Ordered, independently checkable per-match files contain only filtered training rows.
    paths = [out/"fit"/f'{i["rule"]}-{i["seed"]}-{i["team"]}-a2.txt' for i in (r["identity"] for r in rows)]
    signature = dict(parent=digest(parent), targets=[digest(p) for p in paths])
    if marker.exists():
        old = read(marker)
        if old["signature"] != signature or old["sha"] != digest(candidate):
            raise ValueError("export checkpoint corrupted")
        return candidate,old
    batches = out/"targets.txt"
    with batches.open("wb") as stream:
        for p in paths:
            with p.open("rb") as src:
                shutil.copyfileobj(src, stream)
    tmp = out/"weights.partial"
    result = native("dark","w11-train",parent,batches,tmp)
    if result["rows"] != sum(r["rows"] for r in rows):
        raise ValueError("truncated targets or duplicate training examples")
    tmp.replace(candidate)
    result.update(signature=signature,sha=digest(candidate))
    write_receipt(marker,result)
    return candidate,result


def paired_gate(out, attempt, parent, candidate):
    result = {}
    for rule in PROFILES:
        groups = []
        for label, model in (("candidate",candidate),("control",parent)):
            group = []
            for seed in range(SEEDS[f"gate{attempt}"], SEEDS[f"gate{attempt}"]+4):
                for team in range(2):
                    check_running(WORK)
                    group.append(game(out/"gate"/label,rule,seed,team,0,model,parent))
            groups.append(group)
        result[rule] = paired(*groups)
    return result


def attempt_generation(attempt, interrupt=None):
    verify()
    check_running(WORK)
    if attempt not in (1,2):
        raise ValueError("attempt outside frozen budget")
    stored=WORK/"registry.json"
    state=read(stored) if stored.exists() else init_ledger(WORK)
    if len(state["history"]) >= attempt:
        # A completed decision is read only. Changed orchestration can never resume a partial generation.
        if state["seal"]["freeze"]!=digest(WORK/"freeze.json") or state["seal"]["three_arm"]!=digest(WORK/"pilot.json"):
            raise ValueError("completed run inputs changed")
        if digest(Path(state["parent"]))!=state["sha"]:
            raise ValueError("completed run parent changed")
        result = state["history"][attempt-1]
        if digest(WORK/f"gen{attempt}"/"candidate.bin")!=result["candidate_sha"]:
            raise ValueError("completed candidate no longer matches ledger")
        return result
    state=init_ledger(WORK)
    if len(state["history"]) != attempt-1:
        raise ValueError("missing predecessor")
    parent=Path(state["parent"])
    out=WORK/f"gen{attempt}"
    out.mkdir(exist_ok=True)
    started=time.perf_counter()
    rows=[]
    for rule in PROFILES:
        for seed in range(SEEDS[f"fit{attempt}"], SEEDS[f"fit{attempt}"]+4):
            check_running(WORK)
            rows.append(game(out/"fit",rule,seed,0,2,parent,parent,True))
            if interrupt=="after-first-sample":
                raise Interruption()
    fit_done=time.perf_counter()
    candidate, training=fit_export(out,parent,rows)
    trained=time.perf_counter()
    comparisons=paired_gate(out,attempt,parent,candidate)
    ended=time.perf_counter()
    write_receipt(out/"timing.json",dict(fit_wall=fit_done-started,train_export_wall=trained-fit_done,
                  gate_wall=ended-trained,whole_wall=ended-started,network_update_s=training["seconds"],
                  fit_natural=sum(r["score"]>=0 for r in rows),fit_wdl=[sum(r["score"]==n for r in rows) for n in (2,1,0)],
                  fit_rows={k:sum(r["rows"] for r in rows if r["identity"]["rule"]==k) for k in PROFILES}))
    result=commit_gate(WORK,attempt,candidate,comparisons,read(WORK/"pilot.json"))
    if interrupt=="after-pointer":
        raise Interruption()
    return result


def synthetic_branches():
    with tempfile.TemporaryDirectory(dir=WORK) as td:
        folder=Path(td)
        copied=folder/"candidate.bin"
        shutil.copyfile(WORK/"gen1/candidate.bin",copied)
        win=dict(coverage=1.,points=12.,ci=[2.,22.])
        gates={k:win for k in PROFILES}
        pilot={k:dict(learn_vs_bare=win,learn_vs_constant=win) for k in PROFILES}
        one=commit_gate(folder,1,copied,gates,pilot)
        assert one["accepted"] and init_ledger(folder)["parent"]==str(copied)
        assert one==commit_gate(folder,1,copied,gates,pilot)
        two=commit_gate(folder,2,BASE,gates,pilot,faults=1)
        assert not two["accepted"] and init_ledger(folder)["parent"]==str(copied)
        (folder/"STOP").touch()
        fingerprint=digest(folder/"registry.json")
        try:
            commit_gate(folder,3,BASE,gates,pilot)
        except InterruptedError:
            pass
        else:
            raise AssertionError("STOP ignored")
        assert digest(folder/"registry.json")==fingerprint
    return dict(accept=True,reject=True,stop=True,idempotent=True,synthetic=True)


def generation(n):
    if n==1 and not (WORK/"gen1/fit").exists():
        try:
            attempt_generation(1,"after-first-sample")
        except Interruption:
            pass
    first=WORK/f"gen{n}/fit/dark-{SEEDS[f'fit{n}']}-0-a2.json"
    before=(digest(first),first.stat().st_mtime_ns) if first.exists() else None
    if n==2:
        try:
            attempt_generation(2,"after-pointer")
        except Interruption:
            pass
    result=attempt_generation(n)
    reg=WORK/"registry.json"
    stable=digest(reg)
    if n==1 and before is not None:
        assert before==(digest(first),first.stat().st_mtime_ns)
    assert attempt_generation(n)==result and digest(reg)==stable
    write_receipt(WORK/f"gen{n}/recovery.json",dict(ledger_idempotent=True,
        first_sample_preserved=bool(n==1 and before is not None),post_pointer_resume=n==2,
        synthetic=synthetic_branches() if n==2 else None))


def benchmark():
    verify()
    rows=[]
    signature=None
    workloads=[(rule,SEEDS["speed"]+i,i%2) for i in range(6) for rule in PROFILES]
    for workers in (1,2,4,6):
        out=WORK/f"speed-{workers}"
        start=time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures=[ex.submit(game,out,rule,seed,team,2) for rule,seed,team in workloads]
            games=[f.result() for f in futures]
        elapsed=time.perf_counter()-start
        hashes=[(g["trace"],g["opening"],g["score"],g["plies"]) for g in games]
        if signature is None:
            signature=hashes
        assert hashes==signature
        sums={k:sum(g[k] for g in games) for k in ("native_s","posterior_s","search_s","policy_s")}
        rows.append(dict(workers=workers,elapsed=elapsed,games=len(games),games_per_hour=len(games)*3600/elapsed,
                         natural=sum(g["score"]>=0 for g in games),**sums))
    write_receipt(WORK/"speed.json",dict(rows=rows,same_trajectories=True,seeds=SEEDS["speed"],
                  workload="matched native searches, including independent-draw diagnostics"))


def route(stage):
    if stage in ("gen1","gen2"):
        return generation(int(stage[-1]))
    if stage=="speed":
        if any((WORK/f"speed-{n}").exists() for n in (1,2,4,6)):
            raise ValueError("benchmark timing requires fresh game receipts")
        return benchmark()
    raise ValueError(stage)

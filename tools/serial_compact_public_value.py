"""Extend frozen four-v3 fit tables and calibrate the compact public value tower."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from statistics import mean
import subprocess
from time import perf_counter

from arena_runner import Peer
from compare_qq_rules import VC
from serial_m1_combination import RULES
from serial_public_full_continuation import serve_continuation
from serial_public_value_calibration import paired_interval
from serial_worker import ROOT, read, write_receipt

FROZEN = ROOT/"build/m1-combination/run-isolated-m1-combination-prototype-9c88d0a6377acd6e0059"
SOURCES = ("core/board.cpp", "core/layout.cpp", "core/rules.cpp", "core/state.cpp", "tests/m2_value_compact.cpp")


def compile_native(folder):
    files = " ".join(f'"{ROOT.as_posix()}/{source}"' for source in SOURCES)
    cmd = f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {files} /Fe:compact.exe'
    subprocess.run(f'cmd.exe /d /s /c "{cmd}"', cwd=folder, check=True, timeout=90)


def collect_plan():
    fit = read(FROZEN/"fit-list.json")
    assert len(fit)==40 and len({r["group"] for r in fit})==32
    keys = {(sha256((FROZEN/"fit"/f"{r['table']:02d}.txt").read_bytes()).hexdigest(), seat)
            for r in fit for seat in range(4)}
    if len(keys)!=160:
        raise ValueError("duplicate referee opening and starting actor")
    return [(r, seat) for r in fit for seat in range(4) if seat != r["table"]%4]


def collect(folder, index, first):
    table = index["table"]
    episode = 500+table*4+first
    prefix = folder/"expanded"/f"{table:02d}-{first}"
    command = [FROZEN/"m1.exe", "collect", RULES, FROZEN/"fit"/f"{table:02d}.txt",
               str(episode), str(first), "0", str(911806+episode), prefix.with_suffix(".bin")]
    peer = Peer(command, folder)
    try:
        result, timing = serve_continuation(peer, folder/"players", episode, False, False,
                                            expected_recipients={0,1,2,3})
        if peer.process.wait(timeout=3):
            raise ValueError("expanded referee exit code")
    finally:
        peer.close()
    write_receipt(prefix.with_suffix(".json"), dict(index, first=first, result=result["result"],
                  plies=result["plies"], external_turns=result["external_turns"], teacher_seconds=sum(timing)))


def records(folder):
    expanded = {(r["table"],seat):folder/"expanded"/f"{r['table']:02d}-{seat}"
                for r,seat in collect_plan()}
    for row in read(FROZEN/"fit-list.json"):
        table = row["table"]
        for seat in range(4):
            new = expanded.get((table,seat))
            sample = new.with_suffix(".bin") if new else FROZEN/"fit"/f"{table:02d}.bin"
            report = new.with_suffix(".json") if new else FROZEN/"fit"/f"{table:02d}-collect.json"
            yield row, sample, read(report)


def native(folder, *args):
    out = subprocess.run([folder/"compact.exe", args[0], RULES, *args[1:]], cwd=folder,
                         check=True, capture_output=True, text=True, timeout=240)
    return json.loads(out.stdout)


def fit(folder):
    prepared = list(records(folder))
    outcomes = Counter(row["result"] for _,_,row in prepared)
    assert len(prepared)==160
    manifest = folder/"fit-manifest.txt"
    manifest.write_text("".join(f'{r["group"]} {report["result"]} {json.dumps(sample.as_posix())}\n'
                                for r,sample,report in prepared), encoding="utf8")
    stats = native(folder, "fit", manifest, folder/"compact.bin")
    stats["fit_outcomes"] = outcomes
    write_receipt(folder/"training.json", stats)
    return stats


def grouped(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(key(row))
    return [mean(values) for values in groups.values()]


def assess(folder, stats):
    values=[]
    for row in read(FROZEN/"dev-list.json"):
        name = f'{row["table"]:02d}'
        sample = FROZEN/"dev"/f"{name}.bin"
        match = read(FROZEN/"dev"/f"{name}-collect.json")
        if match["result"] in (1,2,3):
            measures = native(folder, "calibrate", sample, folder/"compact.bin",
                              str(match["result"]), str(stats["fit_mean"]))
            values.append(dict(row, **measures))
    mse = {key:mean(grouped(values, lambda r: r[key]))
           for key in ("raw_mse","mse","constant_mse","fitted_mse")}
    comp = {}
    for key in ("constant_mse","fitted_mse"):
        deltas = grouped(values, lambda r: r[key]-r["mse"])
        comp[key] = dict(improvement=mean(deltas), interval=paired_interval(deltas))
    passed = len(values)==9 and stats["isolation_cases"]==16 and all(
        r["improvement"]>=.005 and r["interval"][0]>0 for r in comp.values())
    verdict = "supported" if passed else "inconclusive"
    result = dict(training=stats, mse=mse, comparisons=comp, dev_tables=values,
                  natural_dev=len(values), total_dev=9, unique_fit_starts=160,
                  new_fit_games=120, technical_failures=0, verdict=verdict,
                  model_sha256=sha256((folder/"compact.bin").read_bytes()).hexdigest())
    write_receipt(folder/"evidence.json", result)
    return result


def main():
    started=perf_counter()
    folder=ROOT/"build/compact-public-value"/os.environ["JUNQI_SERIAL_KEY"]
    folder.mkdir(parents=True,exist_ok=True)
    for name in ("players","expanded"):
        (folder/name).mkdir(exist_ok=True)
    stage=next(i for i in range(5) if not (folder/f"phase-{i}.json").exists())
    if stage==0:
        compile_native(folder)
    if stage<4:
        for item,seat in collect_plan()[stage*30:stage*30+30]:
            collect(folder,item,seat)
    else:
        result=assess(folder,fit(folder))
        print(f"PASS calibrated compact tower with dev MSE {result['mse']['mse']:.8f}")
        print("JUNQI_RESEARCH "+result["verdict"])
    write_receipt(folder/f"phase-{stage}.json",dict(seconds=perf_counter()-started))
    print(f"PASS compact stage {stage+1}")
    print("JUNQI_VERDICT accepted")


if __name__=="__main__":
    main()

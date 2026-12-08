"""Run the preregistered local M1 experiment through five serial receipts."""
from collections import Counter, defaultdict
import json
import os
from statistics import mean
import subprocess
from time import perf_counter

from arena_runner import Peer, PeerFault
from compare_qq_rules import VC
from serial_grandmaster_v4 import PRIOR
from serial_public_full_continuation import serve_continuation
from serial_public_value_calibration import paired_interval
from serial_public_teacher_replies import PLAYER
from serial_worker import ROOT, read, write_receipt

RULES = ROOT/"config/ruleset-selfplay.json"
BASELINE = (ROOT/"build/public-target-ablation"
            /"ablate-public-target-context-on-shared-teacher-data-2b35b788512ce98f7ff7/matched-target.bin")
SPLIT = PRIOR/"split-private.json"
FIT_COUNT, DEV_COUNT = 40, 9
PAIR_COUNT = DEV_COUNT*4


def compile_native(folder):
    sources = ("core/board.cpp", "core/layout.cpp", "core/rules.cpp", "core/state.cpp", "tests/m1_prototype.cpp")
    files = " ".join(f'"{ROOT.as_posix()}/{source}"' for source in sources)
    cmd = f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {files} /Fe:m1.exe'
    subprocess.run(f'cmd.exe /d /s /c "{cmd}"', cwd=folder, check=True, timeout=90)


def allow_lists(folder):
    # Only this trusted preparation step sees the split container. The historical
    # confirmation family entries are never selected or passed to another process.
    split = read(SPLIT)
    seen_families, seen_layouts = set(), set()
    for fold, families, tables in (("fit", 32, FIT_COUNT), ("dev", 8, DEV_COUNT)):
        groups = split[fold]
        if len(groups) != families or sum(map(len, groups)) != tables:
            raise ValueError("R768 split cardinality differs")
        rows = []
        source = folder/fold
        source.mkdir(exist_ok=True)
        for group, members in enumerate(groups):
            for family, layouts in members:
                vector = tuple(rank for seat in layouts for rank in seat)
                if family in seen_families or vector in seen_layouts:
                    raise ValueError("R768 public experiment allow lists overlap")
                seen_families.add(family)
                seen_layouts.add(vector)
                number = len(rows)
                opening = source/f"{number:02d}.txt"
                opening.write_text(" ".join(map(str, vector)), encoding="ascii")
                rows.append(dict(group=group, table=number))
        write_receipt(folder/f"{fold}-list.json", rows)


def native_json(folder, *args, timeout=110):
    run = subprocess.run([folder/"m1.exe", args[0], RULES, *args[1:]], cwd=folder,
                         check=True, capture_output=True, text=True, timeout=timeout)
    return json.loads(run.stdout)


def run_game(folder, fold, index, mode, focal):
    number = index["table"]
    first = number % 4
    # Both focal arms get the same episode as well as the same RNG seed.
    seed = (910799 if fold == "fit" else 910800)+number*4+focal
    episode = 1+number*4+focal
    data = folder/fold
    target = {"collect": data/f"{number:02d}.bin", "old": BASELINE, "new": folder/"candidate.bin"}[mode]
    args = [folder/"m1.exe", mode, RULES, data/f"{number:02d}.txt",
            str(episode), str(first), str(focal), str(seed), target]
    recipients = {0, 1, 2, 3} if mode == "collect" else {focal ^ 1, focal ^ 2}
    peer = Peer(args, folder)
    try:
        row, times = serve_continuation(peer, folder/"players", episode, False, False,
                                        expected_recipients=recipients)
        if peer.process.wait(timeout=3):
            raise ValueError("M1 referee failed clean close")
    finally:
        peer.close()
    row = {k: row[k] for k in ("score", "result", "plies", "external_turns", "first_focal")}
    return dict(index, **row, focal=focal, teacher_seconds=round(sum(times), 4))


def attempt(folder, fold, index, mode, focal, path):
    began = perf_counter()
    try:
        row = run_game(folder, fold, index, mode, focal)
        write_receipt(path, dict(row, seconds=round(perf_counter()-began, 4)))
        return row
    except (OSError, PeerFault, ValueError, subprocess.SubprocessError) as error:
        write_receipt(path, dict(technical_failure=type(error).__name__, seconds=round(perf_counter()-began, 4)))
        raise RuntimeError(f"M1 {mode} technical failure, local receipt {path.name}") from None


def collect(folder, fold, indices):
    for index in indices:
        path = folder/fold/f"{index['table']:02d}-collect.json"
        attempt(folder, fold, index, "collect", 0, path)


def training(folder):
    manifests = []
    for index in read(folder/"fit-list.json"):
        number = index["table"]
        data = folder/"fit"
        row = read(data/f"{number:02d}-collect.json")
        path = (data/f"{number:02d}.bin").as_posix()
        manifests.append(f"{index['group']} {row['result']} {json.dumps(path)}")
    manifest = folder/"fit-manifest.txt"
    manifest.write_text("\n".join(manifests)+"\n", encoding="utf8")
    stats = native_json(folder, "train", manifest, folder/"candidate.bin", timeout=260)
    write_receipt(folder/"training.json", stats)
    print("M1 training "+json.dumps(stats, separators=(",", ":")))


def eval_tables(folder, indices, fitted_mean):
    for index in indices:
        number = index["table"]
        data = folder/"dev"
        collect(folder, "dev", [index])
        row = read(data/f"{number:02d}-collect.json")
        if row["score"] >= 0:
            metrics = native_json(folder, "calibrate", data/f"{number:02d}.bin", folder/"candidate.bin",
                                  str(row["result"]), str(fitted_mean))
            write_receipt(data/f"{number:02d}-value.json", dict(index, **metrics))
        for focal in range(4):
            p = data/f"{number:02d}-{focal}"
            old = attempt(folder, "dev", index, "old", focal, p.with_suffix(".old.json"))
            new = attempt(folder, "dev", index, "new", focal, p.with_suffix(".new.json"))
            diff = new["first_focal"] != old["first_focal"] and min(new["first_focal"], old["first_focal"]) >= 0
            write_receipt(p.with_suffix(".pair.json"), dict(index, focal=focal, old=old["score"], new=new["score"],
                          first_choice_changed=diff, seconds=round(old["teacher_seconds"]+new["teacher_seconds"], 4)))


def by_family(rows, metric):
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(metric(row))
    return [mean(values) for values in groups.values()]


def estimate(deltas):
    return dict(delta=mean(deltas), interval=paired_interval(deltas), families=len(deltas)) if deltas else None


def results(paired, values):
    complete = [p for p in paired if min(p["old"], p["new"]) >= 0]
    natural = estimate(by_family(complete, lambda p: (p["new"]-p["old"])*.5))
    worst = by_family(paired, lambda p: max(0, p["new"])*.5-(p["old"]*.5 if p["old"] >= 0 else 1))
    best = by_family(paired, lambda p: (p["new"]*.5 if p["new"] >= 0 else 1)-max(0, p["old"])*.5)
    policy = dict(natural=natural, coverage=len(complete)/PAIR_COUNT, paired=len(paired), natural_pairs=len(complete),
                  pessimistic=estimate(worst), missing_bounds=[mean(worst), mean(best)],
                  changed_first=sum(p["first_choice_changed"] for p in paired),
                  old_outcomes=Counter(p["old"] for p in paired), new_outcomes=Counter(p["new"] for p in paired))
    policy["passed"] = bool(len(paired) == PAIR_COUNT and policy["coverage"] >= .9 and natural
                            and natural["delta"] >= .1 and natural["interval"][0] > 0
                            and policy["pessimistic"]["interval"][0] > 0)
    comparisons = {baseline: estimate(by_family(values, lambda r: r[baseline]-r["mse"]))
                   for baseline in ("constant_mse", "fitted_mse")}
    value = dict(coverage=len(values)/DEV_COUNT, tables=len(values), comparisons=comparisons,
                 mse={m: mean(by_family(values, lambda r: r[m])) if values else None
                      for m in ("mse", "constant_mse", "fitted_mse")},
                 samples=sum(r["rows"] for r in values), seats=sum(r["seats"] for r in values))
    value["passed"] = value["coverage"] >= .9 and all(
        c and c["delta"] >= .005 and c["interval"][0] > 0 for c in comparisons.values())
    return policy, value


def settle(folder):
    fit = sorted((folder/"fit").glob("*-collect.json"))
    dev = sorted((folder/"dev").glob("*-collect.json"))
    pairs = [read(p) for p in sorted((folder/"dev").glob("*.pair.json"))]
    values = [read(p) for p in sorted((folder/"dev").glob("*-value.json"))]
    policy, value = results(pairs, values)
    technical = sum("technical_failure" in read(p) for p in [*fit, *dev, *(
        p for p in (folder/"dev").glob("*.json") if p.suffixes in [[".old", ".json"], [".new", ".json"]])])
    verdict = "supported" if policy["passed"] and value["passed"] and not technical else "inconclusive"
    receipts = sorted(folder.glob("phase-*.json"))
    seconds = sum(read(p)["seconds"] for p in receipts)
    result = dict(policy=policy, value=value, training=read(folder/"training.json"),
                  fit_teacher_outcomes=Counter(read(p)["result"] for p in fit),
                  dev_teacher_outcomes=Counter(read(p)["result"] for p in dev),
                  technical_failures=technical, rules="four-dark-no-reveal", verdict=verdict,
                  planned_pairs=PAIR_COUNT, phase_seconds=round(seconds, 3))
    write_receipt(folder/"evidence.json", result)
    print("M1 evidence "+json.dumps(result, separators=(",", ":")))
    print("JUNQI_RESEARCH "+verdict)


def main():
    began = perf_counter()
    folder = ROOT/"build/m1-combination"/os.environ["JUNQI_SERIAL_KEY"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder/"players").mkdir(exist_ok=True)
    stage = next(i for i in range(5) if not (folder/f"phase-{i}.json").exists())
    if stage == 0:
        compile_native(folder)
        allow_lists(folder)
    if stage < 2:
        indices = read(folder/"fit-list.json")
        collect(folder, "fit", indices[stage*20:stage*20+20])
    elif stage == 2:
        training(folder)
    else:
        indices = read(folder/"dev-list.json")
        eval_tables(folder, indices[:4] if stage == 3 else indices[4:], read(folder/"training.json")["fitted_mean"])
    write_receipt(folder/f"phase-{stage}.json", dict(seconds=round(perf_counter()-began, 3)))
    if stage == 4:
        settle(folder)
    print(f"M1 stage {stage+1}/5 finished in {perf_counter()-began:.2f}s")
    print("JUNQI_VERDICT accepted")


if __name__ == "__main__":
    main()

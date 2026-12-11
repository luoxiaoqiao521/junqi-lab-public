"""Measure fixed-node DP coverage on the frozen NB game trajectories."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from time import perf_counter

from pilot import CONFIG, PROFILES, ROOT, WORK, digest, panel, summarize


def build(directory):
    sys.path.insert(0, str(ROOT / "tests/nb"))
    import build as native
    native.WORK = directory
    source = Path(__file__).with_name("pilot.cpp").read_text(encoding="utf-8")
    replace = native.replace
    source = replace(source, '"../nb/diagnostic.cpp"', '"../../../tests/nb/diagnostic.cpp"')
    source = replace(source, '"../../sim/dark_proof.h"', '"../../../sim/dark_proof.h"')
    source = replace(source, 'bool diagnostic) {', 'bool diagnostic,int only_attempt) {')
    source = replace(source, '  Pilot stats;', '  Pilot stats;\n  int attempt_index=0, checked_misses=0;')
    source = replace(source, '    const auto proof=eligible ?',
                     '    const bool tested=eligible && (only_attempt<0 || attempt_index==only_attempt);\n'
                     '    attempt_index+=eligible;\n    const auto proof=tested ?')
    source = replace(source, '    if (eligible) stats.attempts.push_back(elapsed);\n    stats.eligible+=eligible;',
                     '    if (tested) stats.attempts.push_back(elapsed);\n    stats.eligible+=tested;')
    source = replace(source, '      ++stats.missed;', '      ++stats.missed;\n      checked_misses+=tested;')
    source = replace(source, '  output(stats,seed,opening,trajectory,state);',
                     '  output(stats,seed,opening,trajectory,state);\n  std::cout<<checked_misses<<\'\\n\';')
    source = replace(source, 'argc==5,"pilot needs rules, seed, config, diagnostic switch"',
                     'argc==7,"sweep needs rules, seed, depth, nodes, diagnostic switch, and attempt index"')
    start = source.index('    const auto cfg=')
    end = source.index('    return 0;', start)
    source = source[:start] + '''    const int depth=std::stoi(argv[3]);
    const unsigned nodes=std::stoul(argv[4]);
    expect_value((depth==5 || depth==7) && (nodes==25000 || nodes==250000 || nodes==2500000),
                 "unexpected sensitivity budget");
    measure(std::stoull(argv[2]),rules,{depth,nodes,std::chrono::milliseconds(0)},
            std::string_view(argv[5])=="1",std::stoi(argv[6]));
''' + source[end:]
    path = directory / "sweep.cpp"
    path.write_text(source, encoding="utf-8")
    native.build("sweep", path)


def game(executable, budget, request, deadline):
    baseline, ordinal = request
    profile, seed = baseline["profile"], baseline["seed"]
    expected_misses = sum(bucket[4] for bucket in baseline["buckets"])
    argv = [executable, ROOT / "config" / PROFILES[profile], str(seed), *map(str,budget),
            "1" if expected_misses else "0", str(ordinal)]
    remaining = deadline-perf_counter()
    if remaining<=0:
        return None
    try:
        result = subprocess.run(argv, capture_output=True, timeout=remaining, check=True)
    except subprocess.TimeoutExpired:
        return None
    line, checked_misses = result.stdout.splitlines()
    row = json.loads(line)
    if any(row[key]!=baseline[key] for key in ("seed", "opening", "trajectory", "result", "plies")):
        raise ValueError(f"NB trajectory mismatch for {profile}/{seed}")
    if row["missed"]!=expected_misses or (ordinal>=0 and row["eligible"]!=1):
        raise ValueError(f"NB missed-root or attempt count mismatch for {profile}/{seed}")
    return dict(row, profile=profile, probe_ordinal=ordinal, checked_misses=int(checked_misses))


def stats_for(rows, seconds, sampled):
    summary = summarize(rows)
    keys_with_change = {(r["profile"],r["seed"]) for r in rows if r["overrides"]>0}
    recovered = {(r["profile"],r["seed"]) for r in rows if r["recovered"]>0}
    checked = {(r["profile"],r["seed"]) for r in rows if r["checked_misses"]>0}
    games = {(r["profile"],r["seed"]) for r in rows}
    return dict(roots=summary["eligible"] if sampled else summary["plies"], games=len(games),
                attempted=summary["eligible"], proven=summary["won"], changed=summary["overrides"],
                games_changed=len(keys_with_change), recovered=len(recovered), missed_games_checked=len(checked),
                unresolved=summary["budget"], ambiguity=summary["ambiguous"], attempt_ms=summary["attempt_ms"],
                seconds=seconds, roots_per_second=(summary["eligible"] if sampled else summary["plies"])/seconds)


def run_arm(directory, requests, budget, deadline, workers, sampled=False, suffix=""):
    name = f"d{budget[0]}-n{budget[1]}" + ("-probe" if sampled else "") + suffix
    started = perf_counter()
    output = directory / f"{name}.jsonl"
    rows = []
    reason = "complete"
    with ThreadPoolExecutor(max_workers=workers) as pool, output.open("x", encoding="utf-8") as stream:
        for offset in range(0,len(requests),workers):
            tasks = [pool.submit(game,directory / "sweep.exe",budget,request,deadline)
                     for request in requests[offset:offset+workers]]
            for task in as_completed(tasks):
                row = task.result()
                if row is None:
                    reason = "compute deadline"
                    continue
                rows.append(row)
                print(json.dumps(row),file=stream,flush=True)
            if reason!="complete":
                break
            if (budget[1]==2500000 and sum(row["eligible"] for row in rows)>=24 and
                    stats_for(rows,perf_counter()-started,sampled)["attempt_ms"]["p99"]>1000):
                reason = "P99 crossed 1000 ms"
                break
            if len(rows)%48==0:
                print(f"{name} finished {len(rows)}/{len(requests)}",flush=True)
    stats = dict(stats_for(rows,perf_counter()-started,sampled), depth=budget[0], nodes=budget[1],
                 reason=reason, sampled=sampled, sha256=digest(output))
    print(json.dumps(stats),flush=True)
    return rows, stats


def sample_requests(rows, ordered):
    by_key = {(r["profile"],r["seed"]): r["eligible"] for r in rows}
    probe_pool = [(base,ordinal) for base in ordered
                  for ordinal in range(by_key.get((base["profile"],base["seed"]),0))]
    rng = Random(20261211)
    return rng.sample(probe_pool,min(100,len(probe_pool)))


def finish_medium(directory, baseline, workers):
    started = perf_counter()
    previous = json.loads((directory / "summary.json").read_bytes())
    manifest = json.loads((directory / "inputs.json").read_bytes())
    raw = directory / "d5-n250000.jsonl"
    medium = previous["results"][1]
    if medium["reason"]!="compute deadline" or digest(raw)!=medium["sha256"] or (
            digest(baseline)!=manifest[baseline.name] or digest(directory / "sweep.exe")!=manifest["sweep.exe"]):
        raise ValueError("the 250k checkpoint does not match the original sweep")
    rows = [json.loads(line) for line in raw.read_bytes().splitlines()]
    finished = {(row["profile"],row["seed"]) for row in rows}
    pending = [(row,-1) for row in panel(baseline,0) if (row["profile"],row["seed"]) not in finished]
    deadline = started + 895 - previous["seconds"]
    added, stats = run_arm(directory,pending,(5,250000),deadline,workers,suffix="-resume")
    rows.extend(added)
    output = directory / "d5-n250000-combined.jsonl"
    with output.open("x",encoding="utf-8") as stream:
        for row in rows:
            print(json.dumps(row),file=stream)
    combined = dict(stats_for(rows,medium["seconds"]+stats["seconds"],False), depth=5, nodes=250000,
                    reason=stats["reason"], sampled=False, sha256=digest(output))
    previous["results"][1] = combined
    previous["seconds"] += perf_counter()-started
    (directory / "summary-combined.json").write_text(json.dumps(previous,indent=2),encoding="utf-8")
    print(json.dumps(previous),flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", default="budget-sweep")
    parser.add_argument("--finish-250k", action="store_true")
    args = parser.parse_args()
    started = perf_counter()
    deadline = started+895
    directory = WORK / args.output
    workers = json.loads(CONFIG.read_bytes())["lanes"]
    if args.finish_250k:
        finish_medium(directory,args.baseline,workers)
        return
    directory.mkdir()
    build(directory)
    ordered = panel(args.baseline,0)
    widths = (5,25000), (5,250000), (5,2500000), (7,2500000)
    all_requests = [(base,-1) for base in ordered]
    Random(20261212).shuffle(all_requests)
    all_requests.sort(key=lambda request: not any(bucket[4] for bucket in request[0]["buckets"]))
    inputs = [args.baseline, CONFIG, Path(__file__), Path(__file__).with_name("pilot.cpp"),
              ROOT / "sim/dark_proof.h", directory / "sweep.exe", directory / "sweep.cpp"]
    inputs.extend(ROOT / "config" / name for name in PROFILES.values())
    (directory / "inputs.json").write_text(json.dumps({path.name: digest(path) for path in inputs},indent=2),encoding="utf-8")
    base, first = run_arm(directory,all_requests,widths[0],deadline-140,workers)
    _, medium = run_arm(directory,all_requests,widths[1],deadline-100,workers)
    probes = sample_requests(base,ordered)
    _, high = run_arm(directory,probes,widths[2],deadline,workers,True)
    results = [first,medium,high]
    if high["reason"]=="complete" and probes and perf_counter()<deadline:
        _, full = run_arm(directory,all_requests,widths[2],deadline,workers)
        results.append(full)
        if full["reason"]=="complete" and full["attempt_ms"]["p99"]<=1000 and perf_counter()<deadline:
            _, deep = run_arm(directory,probes,widths[3],deadline,workers,True)
            results.append(deep)
            if deep["reason"]=="complete" and perf_counter()<deadline:
                _, full_deep = run_arm(directory,all_requests,widths[3],deadline,workers)
                results.append(full_deep)
    summary = dict(seconds=perf_counter()-started, results=results)
    (directory / "summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps(summary),flush=True)


if __name__ == "__main__":
    main()

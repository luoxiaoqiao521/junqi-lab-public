"""J2 offline checks. Run under tools/cpu_lock.py."""

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
from random import Random
import shutil
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
import j1_bench as j1
from frozen_gates import frozen_gates
from judgment_pairs import compare, rates
from run_job import seals

WORK = ROOT / "build/j2-search-player"
EXE = ROOT / "build/j2_search_player.exe"
SEALED_EXE = WORK / "j2_search_player.exe"
CONFIG = WORK / "search-config.txt"
MODEL_SHA = "e48ed3ffc6c91538a232d54f33dfaefe869c8241da0284e5e4cbed43fbba62e5"
ROOTS_SHA = "cc7e01e3c38b257f9effded554eb6d2a481c6ddf10a799eecadfac3e3c5c82f5"
LABELS_SHA = "36300a21360f5902db5da3c6aff76e40201aeae76900ad07c1071412cc286dc6"
BASE = "flag-route-belief"
SEARCH = "flag-route-search"
JUDGMENTS = {"miss_win": (-1, 2), "enter_loss": (-1,)}
DRAWS = 2000


def configuration():
    if j1.digest(j1.BB.MODEL) != MODEL_SHA:
        raise ValueError("J2 frozen BB model seal differs")
    model = j1.read(j1.BB.MODEL)
    if model["version"] != 1 or len(model["weights"]) != 6:
        raise ValueError("J2 BB model shape differs")
    payload = "1 4 12 2048 3 4000 5 160000\n"
    for fold in model["weights"]:
        if len(fold) != j1.BB.WIDTH or any(not 0 < value <= 1 for value in fold):
            raise ValueError("J2 BB fold shape or weights differ")
        payload += " ".join(map(str, fold)) + "\n"
    packet = payload.encode("ascii")
    WORK.mkdir(exist_ok=True, parents=True)
    if not CONFIG.exists():
        staged = CONFIG.with_suffix(".tmp")
        staged.write_bytes(packet)
        staged.replace(CONFIG)
    if CONFIG.read_bytes() != packet:
        raise ValueError("J2 configuration differs from its frozen inputs")
    return dict(os.environ, JUNQI_SEARCH_CONFIG=str(CONFIG))


def fixtures():
    command = [EXE, j1.RULES[1]]
    missing = subprocess.run(command, env=dict(os.environ, JUNQI_SEARCH_CONFIG=""), capture_output=True)
    if missing.returncode != 1 or b"requires a valid JUNQI_SEARCH_CONFIG" not in missing.stderr:
        raise ValueError("J2 registered search accepted missing configuration")
    subprocess.run(command, env=configuration(), check=True)


def frozen_inputs():
    roots, labels = (j1.WORK / f"{kind}.json" for kind in ("roots", "labels"))
    if j1.digest(roots) != ROOTS_SHA or j1.digest(labels) != LABELS_SHA:
        raise ValueError("J2 frozen roots or labels seal differs")
    j1.B1.verify_trace_seal()
    reference = j1.read(j1.WORK / "panel.json")
    plan, marks = j1.read(roots), j1.read(labels)
    if (plan["header"] != reference["header"] or marks["root_sha256"] != ROOTS_SHA or
            [j1.digest(path) for path in j1.RULES] != plan["header"]["rules"] or
            [j1.digest(path) for path in j1.OBSERVATIONS] != plan["header"]["observation"] or
            j1.digest(j1.HUMAN) != plan["header"]["input_hashes"]["human"] or
            j1.digest(j1.PRIOR) != j1.PRIOR_HASH):
        raise ValueError("J2 replay configuration differs from J1")
    meta = {str(i): [game.group, game.family, game.result, game.plies] for i, game in j1.games(0, j1.TOTAL)}
    if meta != reference["games"]:
        raise ValueError("J2 replay layout families differ from J1")
    root_rows = {(game, ply): (kind, result, actual) for game, ply, kind, result, actual in plan["roots"]}
    label_rows = {(game, ply): rest for game, ply, *rest in marks["rows"]}
    if {key for key, row in root_rows.items() if row[0] == "tactical"} != label_rows.keys():
        raise ValueError("J2 tactical root coverage differs from J1")
    return meta, root_rows, label_rows


def block(stage, seed, start, stop, out, heartbeat, selection, policy):
    pick = j1.read(Path(selection))
    request = []
    for index, game in j1.games(int(start), int(stop)):
        roots = pick.get(str(index))
        if roots:
            request.append(" ".join(map(str, (game.wire[0], index, j1.BB.fold(game), len(roots), *roots, *game.wire[1:]))))
    env = configuration() if policy == SEARCH else dict(os.environ, JUNQI_SEARCH_CONFIG="")
    output = Path(out)
    with output.open("wb") as stream:
        proc = subprocess.run([SEALED_EXE, *j1.RULES, j1.PRIOR, stage, heartbeat, seed, policy],
                              input=("\n".join(request)+"\n").encode("ascii"), env=env, stdout=stream)
    if proc.returncode:
        return proc.returncode
    if stage == "choose":
        rows, timing = [], []
        for line in output.read_text(encoding="ascii").splitlines():
            if line.startswith("D "):
                rows.append(line)
            else:
                record, micros = line.rsplit(" ", 1)
                rows.append(record)
                timing.append(int(micros))
        output.write_bytes(("\n".join(rows)+"\n").encode("ascii"))
        # Keep wall-clock data outside the deterministic result that canaries compare.
        j1.atomic(output.parent.parent / f"latency-{int(start):06d}.json",
                  dict(sha256=j1.digest(output), micros=timing))
    return 0


def measure(name, stage, policy, selected, meta):
    selection = j1.index_roots(selected)
    directory = WORK / name
    ranges = [dict(seed=j1.SEED, start=start, stop=min(j1.TOTAL, start+j1.BLOCK))
              for start in range(0, j1.TOTAL, j1.BLOCK)
              if any(str(i) in selection for i in range(start, min(j1.TOTAL, start+j1.BLOCK)))]
    pick = WORK / f"{name}-selection.json"
    j1.freeze(pick, selection)
    files = (SEALED_EXE, CONFIG, pick, j1.PRIOR, j1.HUMAN, j1.BB.MODEL, *j1.RULES, *j1.OBSERVATIONS,
             *(j1.WORK / f"{kind}.json" for kind in ("panel", "roots", "labels")))
    spec = dict(program="tests/j2/verify.py", sha256=j1.digest(Path(__file__)),
                pins={str(path): j1.digest(path) for path in files},
                sources=["core", "observe", "belief", "strategy", "sim", "config", "tests/j2", "tests/j1_bench.py",
                         "tests/chain_h_factors.py", "tests/chain_h_t1_regenerate.py", "tools/run_job.py"],
                command=["block", stage, "{seed}", "{start}", "{stop}", "{output}", "{heartbeat}", str(pick), policy],
                blocks=ranges, output_dir=str(directory), heartbeat="progress.json", timeout_seconds=3600,
                idle_seconds=120, retries=1, min_free_bytes=536870912, max_isolation_rate=0.02,
                max_consecutive_failures=2, canary_every=12)
    j1.freeze(WORK / f"{name}-job.json", spec)
    print(f"J2 {name} {len(selected)} roots, {len(ranges)} blocks", flush=True)
    started = perf_counter()
    result = j1.run(spec)
    if result["isolated"] or result["sealed"] != len(ranges):
        raise ValueError("J2 stage contains unsealed blocks")
    rows, timing = {}, []
    for index, bounds in enumerate(ranges):
        path = directory / f"block-{index:06d}.bin"
        before = len(rows)
        j1.load_block(path, rows, bounds, meta, selection)
        if stage == "choose":
            lat = j1.read(directory / f"latency-{bounds['start']:06d}.json")
            if lat["sha256"] != j1.digest(path) or len(lat["micros"]) != len(rows)-before:
                raise ValueError("J2 latency rows differ from the sealed decisions")
            timing.extend(lat["micros"])
    if rows.keys() != selected.keys():
        raise ValueError("J2 results differ from sealed root selection")
    return rows, timing, dict(**result, seconds=perf_counter()-started)


def grouped_marks(base, search, labels, roots, meta):
    groups = defaultdict(lambda: defaultdict(lambda: {name: ({}, {}) for name in JUDGMENTS}))
    for source, family, *_ in meta.values():
        groups["human" if source=="human" else "t1"][family]
    for key, (proof, *_, moves) in labels.items():
        source, family, *_ = meta[key[0]]
        opportunity = any(value[0] in (1, 2) for value in moves.values())
        values = groups["human" if source=="human" else "t1"][family]
        for side, rows in enumerate((base, search)):
            result, actual, chosen = rows[key]
            if (result, actual) != roots[key][1:]:
                raise ValueError("J2 selected roots differ from the frozen reference")
            mark = moves[str(chosen)][0]
            for (name, wrong), eligible in zip(JUDGMENTS.items(), (proof==1, opportunity), strict=True):
                if eligible:
                    values[name][side][key] = "unknown" if mark==0 else "wrong" if mark in wrong else "right"
    return groups


def differences(row):
    scores = [rates(*row[start:start+3]) for start in range(0, 12, 3)]
    result = {}
    for method in ("decided", "conservative"):
        a, b, c, d = (score[method] for score in scores)
        result[method] = (c+d) - (a+b) if None not in (a, b, c, d) else None
    return result


def paired(families):
    if not families:
        raise ValueError("J2 paired judgment requires at least one layout family")
    blocks = []
    joined = {name: ({}, {}) for name in JUDGMENTS}
    for family in sorted(families):
        outcomes = {name: compare(*families[family][name]) for name in JUDGMENTS}
        blocks.append([outcomes[name][side][count] for side in ("base", "search")
                       for name in JUDGMENTS for count in ("errors", "decided", "unknown")])
        for name in JUDGMENTS:
            for total, marks in zip(joined[name], families[family][name], strict=True):
                if total.keys() & marks.keys():
                    raise ValueError("J2 paired judgment root belongs to multiple layout families")
                total.update(marks)
    totals = list(map(sum, zip(*blocks, strict=True)))
    rng = Random(j1.SEED)
    point = differences(totals)
    draws = {method: [] for method in point}
    for _ in range(DRAWS):
        resample = list(map(sum, zip(*rng.choices(blocks, k=len(blocks)), strict=True)))
        for method, value in differences(resample).items():
            if value is not None:
                draws[method].append(value)
    report = dict(families=len(blocks), pairs={name: compare(*marks) for name, marks in joined.items()})
    for method, values in draws.items():
        values.sort()
        ci = [values[int((DRAWS-1)*p)] for p in (.025, .975)] if len(values)==DRAWS else None
        report[method] = dict(difference=point[method], ci95=ci, draws=len(values))
    return report


def passes_judgment(report):
    interval = report.get("conservative", {}).get("ci95")
    return interval is not None and interval[1] < 0


def sealed_baseline(meta, roots):
    directory = j1.WORK / "policy-2"
    selection = j1.index_roots(roots)
    plan = j1.read(j1.WORK / "policy-2-job.json")
    if plan["command"][-2] != BASE:
        raise ValueError("J1 sealed policy is not the J2 baseline")
    blocks = plan["blocks"]
    hashes, _ = seals(directory / "manifest.jsonl", len(blocks))
    rows = {}
    for index, bounds in enumerate(blocks):
        path = directory / f"block-{index:06d}.bin"
        if j1.digest(path) != hashes.get(index):
            raise ValueError("J1 baseline block seal differs")
        if (WORK / "baseline" / path.name).read_bytes() != path.read_bytes().replace(b"\r\n", b"\n"):
            raise ValueError("J2 baseline bytes differ after newline normalization")
        j1.load_block(path, rows, bounds, meta, selection)
    return rows


def frozen():
    WORK.mkdir(exist_ok=True, parents=True)
    checks = {name: result["pass"] for name, result in frozen_gates().items()}
    passed = len(checks)==11 and all(checks.values())
    record = dict(gates=dict(frozen=passed), frozen=checks)
    j1.atomic(WORK / "frozen.json", record)
    print(json.dumps(record, sort_keys=True), flush=True)
    return int(not passed)


def study():
    configuration()
    if not SEALED_EXE.exists():
        staged = SEALED_EXE.with_suffix(".tmp")
        shutil.copyfile(EXE, staged)
        staged.replace(SEALED_EXE)
    meta, roots, labels = frozen_inputs()
    parity, _, parity_run = measure("parity", "parity", "", {k: roots[k] for k in labels}, meta)
    equal = sum(parity[k][2]==1 and parity[k][3:]==row[:-1] and tuple(parity[k][:2])==roots[k][1:]
                for k, row in labels.items())
    print(f"J2 full reconstruction {equal}/{len(labels)}", flush=True)
    if equal != len(labels):
        raise ValueError("J2 full reconstruction or J1 root Analysis differs")
    base, _, baseline_run = measure("baseline", "choose", BASE, roots, meta)
    if base != sealed_baseline(meta, roots):
        raise ValueError("J2 changed the sealed flag-route-belief actions")
    search, micros, search_run = measure("search", "choose", SEARCH, roots, meta)
    marks = grouped_marks(base, search, labels, roots, meta)
    judgment = {source: paired(marks[source]) for source in ("human", "t1")}
    micros.sort()
    latency = {f"p{p}": micros[(len(micros)-1)*p//100]/1000 for p in (50, 95, 99)}
    gate = passes_judgment(judgment["t1"])
    summary = dict(gates=dict(parity=True, baseline=True, judgment=gate), parity=equal, roots=len(roots), judgment=judgment,
                   latency_ms=latency, roots_over_two_seconds=sum(us>2000000 for us in micros),
                   changed=sum(base[k]!=search[k] for k in roots),
                   tactical_changed=sum(base[k]!=search[k] for k in labels), root_sha256=ROOTS_SHA,
                   label_sha256=LABELS_SHA, config_sha256=j1.digest(CONFIG), model_sha256=MODEL_SHA,
                   parity_run=parity_run, baseline_run=baseline_run, search_run=search_run)
    j1.atomic(WORK / "judgment.json", summary)
    print(json.dumps(summary, sort_keys=True), flush=True)
    return int(not gate)


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["block"]:
            sys.exit(block(*sys.argv[2:]))
        parser = argparse.ArgumentParser(description=__doc__)
        modes = dict(fixtures=fixtures, frozen=frozen, study=study)
        parser.add_argument("mode", choices=modes)
        sys.exit(modes[parser.parse_args().mode]())
    except (ValueError, j1.JobError) as issue:
        sys.exit(f"J2 failed: {issue}")
    except Exception as issue:
        sys.exit(f"J2 failed ({type(issue).__name__})")

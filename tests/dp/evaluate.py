"""Native v3 divergence continuation estimate, in independent layout blocks."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
from random import Random
from statistics import mean
import subprocess
import sys
from time import perf_counter

from pilot import CONFIG, ROOT, WORK, digest

sys.path.insert(0, str(ROOT / "tests/nb"))
import build as native
import run as nb

rt, trial = nb.rt, nb.trial
SEEDS = {"direction": (2019128000, 26, 900), "decision": (2019128100, 42, 1500)}
BOOTSTRAP_SEED = 2019128400


def build(compile_binary=True):
    native.WORK = WORK
    path = native.evaluator()
    source = path.read_text(encoding="utf-8")
    patch = native.replace
    source = patch(source, '#include "../../sim/private_player.h"',
                   '#include "../../sim/private_player.h"\n#include "../../sim/dark_proof.h"')
    source = patch(source, '  bool identical;', '  bool identical;\n  dark_proof::Limits limits;')
    source = patch(source, 'PrivatePlayers& native,PrivatePlayers& zero,Rng& rng) const',
                   'PrivatePlayers& native,PrivatePlayers& zero,Rng&) const')
    source = patch(source, '    auto shadow_rng=rng;\n', '')
    source = patch(source, 'else next=candidate.select(view,rules,treatment,shadow_rng);',
                   'else next=dark_proof::pick(view,treatment,rules,limits).move.value_or(old);')
    source = patch(source, '  DecisionHistory treatment(state,trial.candidate.policy,trial.rules);',
                   '  auto mode=trial.candidate.policy; mode.live_belief=!trial.identical && !trial.branch.active;\n'
                   '  DecisionHistory treatment(state,mode,trial.rules);')
    source = patch(source, 'candidate.policy.private_kind==DecisionKind::Private}',
                   '!is_proof_policy(spec.at("candidate").at("policy").str()),\n'
                   '                   dark_proof::load_limits("../../config/dp-dark-proof.json")}')
    path.write_text(source, encoding="utf-8")
    if compile_binary:
        native.build("evaluator", path)
    return path


def layout(seed, directory, pool, control):
    old = trial.arm("v3-native", None, None)
    new = trial.arm("v3-native-proof", None, None)
    started = perf_counter()
    games = pool.map(lambda focal: trial.shadow_leg(seed, focal, "v3-native", old, new, directory), range(4))
    shadow = {(seed, focal): game for focal, game in enumerate(games)}
    points = trial.follow.changed(shadow)
    keys = [(*point, repeat, arm) for point in sorted(points)
            for repeat in range(trial.follow.REPEATS) for arm in ("old", "new")]
    branches = list(pool.map(lambda key: trial.branch_leg(*key, directory, shadow, points, old, new), keys))
    seconds = perf_counter() - started
    zero, controls = {}, []
    if control:
        games = pool.map(lambda focal: trial.shadow_leg(seed, focal, "v3-native", old, old, directory / "control"), range(4))
        zero = {(seed, focal): game for focal, game in enumerate(games)}
        for key, game in zero.items():
            if game["rt"]:
                root = game["rt"][0]
                point = (*key, root["ply"])
                controls.extend(pool.map(lambda arm: trial.branch_leg(*point, 0, arm, directory / "control",
                                                                       zero, {point: root}, old, old), ("old", "new")))
    return dict(seed=seed, shadow=list(shadow.values()), control=list(zero.values()), branches=branches,
                control_branches=controls, treatment_seconds=seconds)


def nb_checks():
    spec = importlib.util.spec_from_file_location("nb_verifier", ROOT / "tests/verify/nb-native-baseline.py")
    checks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checks)
    return checks


def interval(layouts):
    roots = sum(len(block) for block in layouts)
    if sum(bool(block) for block in layouts) < 2:
        return None
    totals = [(sum(row[0] for row in block), sum(row[1] for row in block), len(block)) for block in layouts]
    estimate = 50 * sum(item[0] + item[1] for item in totals) / roots
    rng = Random(BOOTSTRAP_SEED)
    low, high = [], []
    for _ in range(10000):
        rows = rng.choices(totals, k=len(totals))
        count = sum(row[2] for row in rows)
        if count:
            low.append(100 * sum(row[0] for row in rows) / count)
            high.append(100 * sum(row[1] for row in rows) / count)
    low.sort()
    high.sort()
    interval = [low[int(.025 * len(low))], high[int(.975 * len(high))]]
    lower, upper = interval
    return dict(estimate_pp=estimate, interval_pp=interval, bootstrap_with_points=len(low),
                clear=lower>0 or upper<0 or (-2<=lower and upper<=2))


def summary(rows, fingerprint):
    checks = nb_checks()
    layouts, openings = [], set()
    zero_roots = zero_pairs = roots = continuations = truncated = 0
    for index, row in enumerate(rows):
        if row["evidence_sha256"] != fingerprint:
            raise ValueError("evaluation input fingerprint changed")
        shadows = checks.verify_shadows(row["shadow"], row["seed"])
        opening = row["shadow"][0]["opening"]
        if opening in openings:
            raise ValueError("evaluation repeated a starting layout")
        openings.add(opening)
        points = trial.follow.changed(shadows)
        pairs = {checks.branch_key(r): r for r in row["branches"]}
        if len(pairs) != len(row["branches"]):
            raise ValueError("duplicate continuation")
        checks.check_branches(pairs, points, shadows, trial.follow.REPEATS)
        groups = checks.paired_points(pairs)
        layouts.append([tuple(map(mean, zip(*repeats, strict=True))) for repeats in groups.values()])
        roots += sum(len(game["rt"]) for game in row["shadow"])
        continuations += len(pairs)
        truncated += sum(branch["result"] == 4 for branch in pairs.values())
        if index<2:
            matched, tested = checks.check_zero(row, shadows)
            zero_pairs += matched
            zero_roots += tested
    return dict(layouts=len(layouts), changed_layouts=sum(bool(block) for block in layouts), roots=roots,
                points=sum(map(len, layouts)), continuations=continuations, truncations=truncated,
                effect=interval(layouts), zero_pairs=zero_pairs, zero_roots=zero_roots)


def run(segment, block):
    first, layouts, limit = SEEDS[segment]
    directory = WORK / segment
    (directory / "specs").mkdir(parents=True, exist_ok=True)
    (directory / "control/specs").mkdir(parents=True, exist_ok=True)
    files = [CONFIG, WORK / "evaluator.exe", WORK / "evaluator.cpp", ROOT / "sim/dark_proof.h",
             ROOT / "config/ruleset-selfplay-cw.json", ROOT / "config/observation.json", Path(__file__)]
    manifest = directory / "inputs.json"
    plan = dict(seeds=list(range(first, first+layouts)), seconds=limit, bootstrap_seed=BOOTSTRAP_SEED,
                frozen_v3=rt.V3, files={path.name: digest(path) for path in files})
    if manifest.exists() and json.loads(manifest.read_bytes()) != plan:
        raise ValueError("evaluation configuration changed on resume")
    manifest.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    fingerprint = digest(manifest)
    log = directory / "runs.jsonl"
    rows = [json.loads(line) for line in log.read_bytes().splitlines()] if log.exists() else []
    if [row["seed"] for row in rows] != plan["seeds"][:len(rows)]:
        raise ValueError("evaluation seed order changed")
    started = perf_counter()
    deadline = started + min(750 if segment=="decision" else limit, limit-sum(r["seconds"] for r in rows))
    nb.WORK = WORK
    trial.probe.configure()
    rt.EXE, rt.WORK = WORK / "evaluator.exe", WORK
    trial.Game = nb.native_game_class(deadline)
    with ThreadPoolExecutor(max_workers=6) as pool, log.open("a", encoding="utf-8") as stream:
        for index in range(len(rows), min(len(rows)+block, layouts)):
            begin = perf_counter()
            try:
                row = layout(first+index, directory, pool, index<2)
            except subprocess.TimeoutExpired:
                break
            row.update(seconds=perf_counter()-begin, evidence_sha256=fingerprint)
            rows.append(row)
            print(json.dumps(row), file=stream, flush=True)
            print(f"{segment} layouts={len(rows)} continuations={len(row['branches'])}", flush=True)
    result = dict(summary(rows, fingerprint), seconds=sum(r["seconds"] for r in rows),
                  inputs_sha256=fingerprint, runs_sha256=digest(log))
    (directory / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("segment", choices=SEEDS)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--block", type=int)
    args = parser.parse_args()
    if args.build:
        build()
    run(args.segment, args.block or (21 if args.segment=="decision" else 26))


if __name__ == "__main__":
    main()

"""Paired native continuations on the fresh 250k-node DP layout panel."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from random import Random
from statistics import mean
import subprocess
from time import perf_counter

import evaluate as dp
from pilot import PROFILES, ROOT, WORK, digest, timing

FIRST = 2160726000
GAMES = 400
TARGET = 100
BLOCK_SECONDS = 740
TOTAL_SECONDS = 1480
DEPTH, NODES = 5, 250000
DIRECTORY = WORK / "effect-250k"
ENGINE = WORK / "effect_250k.exe"


def build():
    source = dp.build(compile_binary=False).read_text(encoding="utf-8")
    patch = dp.native.replace
    source = patch(source, '    const auto view=observe(state,state.to_move);',
                   '    const auto total_start=Clock::now();\n    const auto view=observe(state,state.to_move);')
    source = patch(source, 'branch.active || state.to_move!=focal', 'branch.active || (identical && state.to_move!=focal)')
    source = patch(source, '    const auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();',
                   '    const auto selected_at=Clock::now();\n'
                   '    const auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(selected_at-start).count();\n'
                   '    const auto total_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(selected_at-total_start).count();')
    source = patch(source, '<<",\\\"ns\\\":"<<ns', '<<",\\\"decision_ns\\\":"<<total_ns<<",\\\"ns\\\":"<<ns')
    source = patch(source, ' && !rules.ccw && !rules.marshal_reveals_flag,"expected CW dark profile"',
                   ' && !rules.ccw,"expected CW profile"')
    source = patch(source, 'dark_proof::load_limits("../../config/dp-dark-proof.json")',
                   f'dark_proof::Limits{{{DEPTH},{NODES},std::chrono::milliseconds(0)}}')
    path = WORK / "effect_250k.cpp"
    path.write_text(source, encoding="utf-8")
    dp.native.build(ENGINE.stem, path)


def profile_of(seed):
    return "dark" if (seed-FIRST)%2==0 else "reveal"


def prepare(deadline):
    dp.nb.WORK = WORK
    dp.trial.probe.configure()
    dp.rt.EXE, dp.rt.WORK = ENGINE, WORK
    base = dp.nb.native_game_class(deadline)

    class ProfileGame(base):
        def __init__(self, seed, focal, spec, lineup):
            super().__init__(seed, focal, spec, lineup)
            profile = profile_of(seed)
            rules = ROOT / "config" / PROFILES[profile]
            self.command[1] = str(rules)
            self.expected_rules = json.loads(rules.read_bytes())["experimental"]
            self.identity["profile"] = profile

    dp.trial.Game = ProfileGame


OLD, NEW = (dp.trial.arm(policy,None,None) for policy in ("v3-native","v3-native-proof"))


def shadow(seed):
    game = dp.trial.shadow_leg(seed,0,"v3-native",OLD,NEW,DIRECTORY)
    if len(game["rt"])!=len(game["events"]) or any(
        (root["ply"],root["actor"],root["old"])!=(index,event[1],event[2:4])
        for index,(root,event) in enumerate(zip(game["rt"],game["events"],strict=True))
    ):
        raise ValueError("all-seat shadow differs from the native baseline replay")
    return game


def keys_and_shadow(game, allowance):
    points = {(game["seed"],root["actor"],root["ply"]):root for root in game["rt"] if root["old"]!=root["new"]}
    selected = dict(list(points.items())[:allowance])
    shadows = {(game["seed"],seat):game for seat in range(4)}
    return points, selected, shadows


def continuations(game, allowance, pool):
    points, selected, shadows = keys_and_shadow(game,allowance)
    keys = [(*point,rep,arm) for point in selected
            for rep in range(dp.trial.follow.REPEATS) for arm in ("old","new")]
    results = list(pool.map(lambda key: dp.trial.branch_leg(*key,DIRECTORY,shadows,selected,OLD,NEW),keys))
    return dict(game=game, detected=len(points), evaluated=len(selected), branches=results)


def layout_stats(records):
    checks = dp.nb_checks()
    groups, seen = [], set()
    tally = dict(games=len(records), firing_games=0, points=0, detected_points=0, shadow_truncations=0,
                 continuation_truncations=dict(old=0,new=0), continuations=0)
    for row in records:
        game = row["game"]
        if game["opening"] in seen:
            raise ValueError("duplicate fresh opening")
        seen.add(game["opening"])
        points, selected, shadows = keys_and_shadow(game,row["evaluated"])
        pairs = {checks.branch_key(branch):branch for branch in row["branches"]}
        if len(pairs)!=len(row["branches"]) or len(points)!=row["detected"] or game["profile"]!=profile_of(game["seed"]):
            raise ValueError("recorded root grid differs")
        checks.check_branches(pairs,selected,shadows,dp.trial.follow.REPEATS)
        tally["firing_games"] += bool(points)
        tally["points"] += len(selected)
        tally["detected_points"] += len(points)
        tally["shadow_truncations"] += game["result"]==4
        tally["continuations"] += len(pairs)
        for branch in pairs.values():
            if branch["profile"]!=game["profile"]:
                raise ValueError("native continuation changed observation profile")
            tally["continuation_truncations"][branch["arm"]] += branch["result"]==4
        groups.append([tuple(map(mean,zip(*values,strict=True))) for values in checks.paired_points(pairs).values()])
    tally["decisions"] = sum(len(row["game"]["rt"]) for row in records)
    for column,name in (("decision_ns","decision_ms"),("ns","hook_ms")):
        tally[name] = timing([{column:[root[column] for root in row["game"]["rt"]]} for row in records],column)
    return groups, tally


def effect(layouts):
    bounds = [(sum(point[0] for point in group),sum(point[1] for point in group)) for group in layouts]
    points = sum(map(len,layouts))
    picked = dp.interval(layouts)
    implied = dict(estimate_pp=50*mean(sum(row) for row in bounds),interval_pp=None) if points else None
    if picked:
        rng = Random(dp.BOOTSTRAP_SEED)
        lo, hi = [], []
        for _ in range(10000):
            draw = rng.choices(bounds,k=len(bounds))
            lo.append(100*mean(row[0] for row in draw))
            hi.append(100*mean(row[1] for row in draw))
        implied["interval_pp"] = [sorted(lo)[250],sorted(hi)[9750]]
    elif points:
        picked = dict(estimate_pp=50*sum(sum(row) for row in bounds)/points,interval_pp=None,clear=False)
    return dict(per_change=picked, implied_per_game=implied)


def summarize(records):
    groups, all_stats = layout_stats(records)
    per_profile = {}
    for profile in PROFILES:
        selected = [row for row in records if row["game"]["profile"]==profile]
        block, tally = layout_stats(selected)
        per_profile[profile] = dict(tally, **effect(block))
    combined = effect(groups)
    clear = bool(combined["per_change"] and combined["per_change"]["clear"])
    return dict(all_stats, **combined, profiles=per_profile, interval_clear=clear,
                decisive=clear and all_stats["points"]>=TARGET, provisional=all_stats["points"]<TARGET)


def manifest():
    paths = [ROOT / "sim/dark_proof.h", ENGINE, WORK / "effect_250k.cpp", Path(__file__),
             Path(dp.__file__), Path(dp.native.__file__), Path(dp.trial.__file__),
             ROOT / "tests/rt/variant_match.cpp", ROOT / "tests/rt/match.cpp",
             ROOT / "config/observation.json", ROOT / "config/observation-reveal.json"]
    paths.extend(ROOT / "config" / rule for rule in PROFILES.values())
    return dict(schema="dp-250k-effect-v1", first=FIRST, game_limit=GAMES, target_points=TARGET,
                depth=DEPTH, nodes=NODES, wall_clock_ms=0, repeats=dp.trial.follow.REPEATS,
                bootstrap_seed=dp.BOOTSTRAP_SEED, frozen_v3=dp.rt.V3,
                files={path.name:digest(path) for path in paths})


def collect(rows, fingerprint, deadline):
    log = DIRECTORY / "runs.jsonl"
    points = sum(row["evaluated"] for row in rows)
    workers = 6
    with ThreadPoolExecutor(max_workers=workers) as pool, log.open("a",encoding="utf-8") as stream:
        for start in range(len(rows),GAMES,workers):
            try:
                games = pool.map(shadow,range(FIRST+start,FIRST+min(start+workers,GAMES)))
                for game in games:
                    row = continuations(game,TARGET-points,pool)
                    row["inputs_sha256"] = fingerprint
                    print(json.dumps(row),file=stream,flush=True)
                    rows.append(row)
                    points += row["evaluated"]
                    if len(rows)%12==0 or points>=TARGET:
                        print(f"250k effect games={len(rows)} points={points}",flush=True)
                    if points>=TARGET or perf_counter()>=deadline:
                        return
            except subprocess.TimeoutExpired:
                return


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    started = perf_counter()
    DIRECTORY.mkdir(exist_ok=True)
    (DIRECTORY / "specs").mkdir(exist_ok=True)
    if args.build:
        build()
    inputs, log, blocks = (DIRECTORY / name for name in ("inputs.json","runs.jsonl","blocks.jsonl"))
    plan = manifest()
    if inputs.exists() and json.loads(inputs.read_bytes())!=plan:
        raise ValueError("effect sweep resumed with different inputs")
    inputs.write_text(json.dumps(plan,indent=2),encoding="utf-8")
    fingerprint = digest(inputs)
    rows = [json.loads(line) for line in log.read_bytes().splitlines()] if log.exists() else []
    history = [json.loads(line) for line in blocks.read_bytes().splitlines()] if blocks.exists() else []
    if [row["game"]["seed"] for row in rows]!=list(range(FIRST,FIRST+len(rows))) or any(
        row["inputs_sha256"]!=fingerprint for row in rows):
        raise ValueError("effect sweep resumed with different layout rows")
    used = sum(block["seconds"] for block in history)
    deadline = started+min(BLOCK_SECONDS,TOTAL_SECONDS-used)-4
    if sum(row["evaluated"] for row in rows)<TARGET and len(rows)<GAMES and perf_counter()<deadline:
        prepare(deadline)
        collect(rows,fingerprint,deadline)
    stats = summarize(rows)
    elapsed = perf_counter()-started
    with blocks.open("a",encoding="utf-8") as stream:
        print(json.dumps(dict(seconds=elapsed, games=len(rows))),file=stream)
    stats.update(seconds=used+elapsed, inputs_sha256=fingerprint, runs_sha256=digest(log))
    (DIRECTORY / "summary.json").write_text(json.dumps(stats,indent=2),encoding="utf-8")
    print(json.dumps(stats),flush=True)


if __name__ == "__main__":
    main()

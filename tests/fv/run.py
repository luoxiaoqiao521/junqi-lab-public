"""Build and run FV in held-lock blocks, with append-only per-layout records."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/fv"
CONFIG = ROOT / "config/fv-full-proof-hook.json"
EG_CONFIG = ROOT / "config/eg-endgame-ladder.json"
RULES = ROOT / "config/ruleset-selfplay-cw.json"
REVEAL = ROOT / "config/ruleset-selfplay-reveal-cw.json"
OBS = ROOT / "config/observation-full.json"
EXE = WORK / "fv.exe"
LOCAL = Path("D:/junqi-lab")
PRIOR = LOCAL / "data/derived/c3-human-layout-prior/marginal.json"
ARCHIVE = LOCAL / "build/eg/small.jsonl"

sys.path.insert(0, str(ROOT / "tools"))
from fast_check import CORE, FLAGS, compiler_env


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def observation_fingerprint(reveal):
    raw = OBS.read_bytes()
    if not reveal:
        return sha256(raw).hexdigest()
    derived = json.loads(raw)
    derived["marshal_reveals_flag"] = True
    return sha256(json.dumps(derived, sort_keys=True, separators=(",", ":")).encode("utf8")).hexdigest()


def config():
    plan = json.loads(CONFIG.read_bytes())
    if (plan["schema_version"] != 1 or plan["pilot_seconds"] != 900 or plan["production_seconds"] != 2400
            or plan["minimum_points"] != 100 or plan["eg_per_tier"] != 50):
        raise ValueError("FV configuration conflicts with ticket")
    return plan


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []


def append(path, value):
    with path.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(value, separators=(",", ":")) + "\n")


def build(name, source):
    env = {name.upper(): value for name, value in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    if driver is None:
        raise RuntimeError("MSVC compiler is unavailable")
    subprocess.run([driver, *FLAGS, "/O2", "/MT", str(ROOT / "tests/fv" / source), *map(str, CORE),
                    f"/Fe:{WORK / name}"], cwd=WORK, env=env, check=True, timeout=180)


def run_game(request, deadline, plan, mode, prior, fingerprints):
    seed, reveal, targets, layout = request
    started = perf_counter()
    rules = REVEAL if reveal else RULES
    spec = WORK / f"{mode}-{seed}.json"
    spec.write_text(json.dumps(dict(mode=mode, targets=targets, eg_limits=json.loads(EG_CONFIG.read_bytes()),
                                    repeats=plan["continuation_repeats"], cap=plan["continuation_cap"])), encoding="utf8")
    remaining = deadline - perf_counter()
    if remaining <= 0:
        raise TimeoutError("FV block reached its deadline")
    output = subprocess.check_output([EXE, rules, prior, str(seed), spec], cwd=ROOT, timeout=remaining)
    *roots, end = [json.loads(line) for line in output.splitlines()]
    if (end["type"] != "end" or (layout is not None and end["layout"] != layout)
            or any(root["type"] != "root" for root in roots)):
        raise ValueError("FV native result integrity failure")
    expect = list(range(end["plies"])) if mode == "probe" else [row["ply"] for row in targets]
    if [row["ply"] for row in roots] != expect:
        raise ValueError("FV native result sequence drift")
    return dict(end, seed=seed, reveal=reveal, roots=roots, schema="FV0001", seconds=perf_counter()-started,
                rules_sha256=fingerprints[rules], observation_sha256=observation_fingerprint(reveal),
                exe_sha256=fingerprints[EXE], config_sha256=fingerprints[CONFIG],
                prior_sha256=fingerprints[prior])


def eg_requests(path, plan):
    if digest(path) != plan["eg_archive_sha256"]:
        raise ValueError("FV requires the frozen EG pilot")
    counts = Counter()
    for game in rows(path):
        if game["focal"] >= 0:
            continue
        targets = []
        for root in game["roots"]:
            tier = root["tier"]
            if tier in (1, 2) and counts[tier] < plan["eg_per_tier"]:
                counts[tier] += 1
                targets.append(root)
        if targets:
            yield game["seed"], game["reveal"], targets, game["layout"]
        if counts == {1: plan["eg_per_tier"], 2: plan["eg_per_tier"]}:
            return
    raise ValueError("missing frozen EG roots")


def points(games):
    return [(game, root) for game in games for root in game["roots"] if root["old"] != root["new"]]


def probe_summary(games, seconds):
    roots = [root for game in games for root in game["roots"]]
    searched = [root for root in roots if root["nodes"]]
    times = sorted(root["ns"]/1e6 for root in searched)
    changed = len(points(games))
    return dict(games=len(games), roots=len(roots), searched=len(searched), fired=sum(r["fired"] for r in roots),
                changed=changed, changed_games=sum(any(r["old"] != r["new"] for r in g["roots"]) for g in games),
                exhausted=sum(r["exhausted"] for r in roots), seconds=seconds,
                p50_ms=times[ceil(.50*len(times))-1] if times else None,
                p99_ms=times[ceil(.99*len(times))-1] if times else None,
                peak_bytes=max((root["peak_bytes"] for root in roots), default=0),
                points_per_minute=changed*60/seconds if seconds else 0)


def work(args, plan, timings):
    stage, budget, mode = args.stage, args.seconds, args.stage
    if stage in ("pilot", "produce"):
        if stage == "produce":
            pilot = [row for row in timings if row["stage"] == "pilot"][-1]
            previous = sum(row["seconds"] for row in timings if row["stage"] in ("pilot", "produce"))
            if pilot["points_per_minute"] * (plan["production_seconds"]/60) < plan["minimum_points"]:
                raise ValueError("FV pilot projects fewer than 100 points within 40 minutes")
            budget = min(budget, plan["production_seconds"]-previous)
        else:
            budget = min(budget, plan["pilot_seconds"])
        mode = "probe"
        first = plan["first_seed"]
        until = first + (plan["pilot_games"] if stage == "pilot" else 10000)
        requests = ((seed, False, [], None) for seed in range(first, until))
    elif stage == "eg":
        requests = eg_requests(args.archive, plan)
    else:
        chosen = points(rows(WORK / "probe.jsonl"))[:plan["minimum_points"]]
        if len(chosen) < plan["minimum_points"]:
            raise ValueError("FV effect requires 100 fresh divergence points")
        grouped = {}
        for game, root in chosen:
            grouped.setdefault(game["seed"], (game["seed"], False, [], game["layout"]))[2].append(root)
        requests = grouped.values()
    return budget, mode, requests


def run(args, plan):
    stage = args.stage
    data_path = WORK / f"{'probe' if stage in ('pilot', 'produce') else stage}.jsonl"
    stage_path = WORK / "timings.jsonl"
    saved = rows(data_path)
    done = {game["seed"] for game in saved}
    prior = args.prior
    fingerprints = {path: digest(path) for path in (RULES, REVEAL, EXE, CONFIG, prior)}
    if fingerprints[prior] != plan["prior_sha256"]:
        raise ValueError("FV opening prior fingerprint mismatch")
    for game in saved:
        if game["exe_sha256"] != fingerprints[EXE] or game["config_sha256"] != fingerprints[CONFIG]:
            raise ValueError("FV evidence differs from this build or configuration")
    if stage == "produce" and len(points(saved)) >= plan["minimum_points"]:
        print("FV already has the required divergence points", flush=True)
        return
    budget, mode, requests = work(args, plan, rows(stage_path))
    if budget <= 0:
        raise ValueError("FV production time exhausted")
    started = perf_counter()
    deadline = started + budget
    requests = (item for item in requests if item[0] not in done)
    with ThreadPoolExecutor(max_workers=plan["lanes"]) as pool:
        while deadline - perf_counter() > 1:
            batch = [item for _ in range(plan["lanes"]) if (item := next(requests, None)) is not None]
            if not batch:
                break
            jobs = [pool.submit(run_game, item, deadline, plan, mode, prior, fingerprints) for item in batch]
            for job in jobs:
                try:
                    game = job.result()
                except (subprocess.TimeoutExpired, TimeoutError):
                    break
                append(data_path, game)
                saved.append(game)
                changed = sum(root["old"] != root["new"] for root in game["roots"])
                print(f"{stage} layout={len(saved)} seed={game['seed']} roots={len(game['roots'])} "
                      f"changed={changed} seconds={game['seconds']:.2f}", flush=True)
            if stage == "produce" and len(points(saved)) >= plan["minimum_points"]:
                break
    seconds = perf_counter() - started
    summary = probe_summary(saved, seconds) if stage == "pilot" else dict(layouts=len(saved), seconds=seconds)
    append(stage_path, dict(summary, stage=stage, exe_sha256=fingerprints[EXE], config_sha256=fingerprints[CONFIG]))
    print(json.dumps(summary), flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "build-resume", "controls", "pilot", "produce", "eg", "effect"))
    parser.add_argument("--seconds", type=int, default=900)
    parser.add_argument("--prior", type=Path, default=PRIOR)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 1150:
        parser.error("FV held-lock blocks must be within 1–1150 seconds")
    WORK.mkdir(parents=True, exist_ok=True)
    if args.stage == "build":
        build("fv.exe", "match.cpp")
    elif args.stage == "build-resume":
        build("fv_resume.exe", "resume.cpp")
    elif args.stage == "controls":
        subprocess.run([EXE, RULES], cwd=ROOT, check=True)
    else:
        run(args, config())


if __name__ == "__main__":
    main()

"""Build and collect FX evidence. Run CPU-heavy stages under tools/cpu_lock.py."""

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
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/fx"
CONFIG = ROOT / "config/fx-v3-full-proof.json"
SOURCE = ROOT / "tests/fx/match.cpp"
EXE = WORK / "match.exe"
BASE = WORK / "base.exe"
ENGINE = WORK / "candidate.exe"
EG_CONFIG = ROOT / "config/eg-endgame-ladder.json"
ARCHIVE = Path("D:/junqi-lab/build/v3m/eg/games.jsonl")
FROZEN = ROOT / "build/private/grandmaster_v3.py"
FROZEN_HASH = "3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad"

sys.path.insert(0, str(ROOT / "tools"))
from fast_check import CORE, FLAGS, compiler_env, key


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.is_file() else []


def append(path, value):
    with path.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(value, separators=(",", ":")) + "\n")


def config():
    cfg = json.loads(CONFIG.read_bytes())
    fixed = dict(schema_version=1, depth=5, nodes=250000, pilot_seconds=900, divergence_seconds=2400,
                 minimum_points=100, whole_blocks=80, dark_games=10, ladder_per_tier=50, equivalence_pp=2)
    if any(cfg[name] != expected for name, expected in fixed.items()) or digest(FROZEN) != FROZEN_HASH:
        raise ValueError("FX configuration conflicts with the ticket or the frozen v3 hash")
    return cfg


def build():
    env = {name.upper(): value for name, value in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    native = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    if driver is None or not native:
        raise RuntimeError("FX requires MSVC and the native v3 build")
    objects = [ROOT / "build/fast-check/obj" / key(src.as_posix())[:20] / (src.stem+".obj")
               for src in (*CORE, *native)]
    subprocess.run([driver, *FLAGS, "/O2", "/MT", "/DJQ_V3M_NATIVE", SOURCE, *objects, f"/Fe:{EXE}"],
                   cwd=WORK, env=env, check=True, timeout=180)


def fingerprints(cfg):
    paths = (CONFIG, SOURCE, EXE, ROOT / cfg["rules"], ROOT / cfg["observation"], EG_CONFIG, FROZEN)
    return {path.relative_to(ROOT).as_posix(): digest(path) for path in paths}


def ladder_requests(cfg):
    if digest(ARCHIVE) != cfg["ladder_sha256"]:
        raise ValueError("FX frozen V3M ladder archive digest differs")
    counts = Counter()
    for game in rows(ARCHIVE):
        targets = []
        for root in game["roots"]:
            tier = root["tier"]
            if tier in (1, 2) and counts[tier] < cfg["ladder_per_tier"]:
                counts[tier] += 1
                targets.append(root)
        if targets:
            yield game["seed"], targets, game["layout"]
        if min(counts[1], counts[2]) == cfg["ladder_per_tier"]:
            return
    raise ValueError("missing frozen ladder roots")


def measure(cfg, stage, forcing, hashes, request, deadline):
    seed, targets, layout = request
    spec = WORK / f"{stage}-{seed}.json"
    eg_limits = json.loads(EG_CONFIG.read_bytes())
    mode = stage
    if stage == "ladder-confirm":
        mode = "ladder"
        eg_limits["tactical_nodes"] = cfg["nodes"]
    spec.write_text(json.dumps(dict(mode=mode, targets=targets, depth=cfg["depth"], nodes=cfg["nodes"],
                                    repeats=cfg["heuristic_repeats"], forcing_first=forcing,
                                    eg_limits=eg_limits)), encoding="utf8")
    started = monotonic()
    if started >= deadline:
        raise TimeoutError("FX stage reached its deadline")
    command = [EXE, ROOT / cfg["rules"], str(seed), spec]
    output = subprocess.check_output(command, cwd=ROOT, timeout=deadline-started)
    if stage == "controls":
        return dict(output=output.decode().strip())
    *roots, end = (json.loads(line) for line in output.splitlines())
    if layout is not None and end["layout"] != layout:
        raise ValueError("FX ladder layout differs")
    return dict(end, seed=seed, schema="FX0001", stage=stage, forcing_first=forcing, roots=roots,
                seconds=monotonic()-started, fingerprints=hashes)


def changed(row, field="proof"):
    return row[field]["new"] != row["old"]


def timing(games, field):
    roots = [root for game in games for root in game["roots"]]
    values = [root[field] for root in roots]
    ns = sorted(v["ns"] for v in values)
    count = len(ns)
    return dict(roots=count, fired=sum(v["fired"] for v in values), changed=sum(changed(r, field) for r in roots),
                exhausted=sum(v["exhausted"] for v in values), peak_bytes=max(v["peak_bytes"] for v in values),
                p50_ms=ns[ceil(.50*count)-1]/1e6, p99_ms=ns[ceil(.99*count)-1]/1e6, max_ms=ns[-1]/1e6)


def confirmation_requests(cfg):
    # Resolve the same unknown move in both arms, keeping the frozen grade in the primary record.
    unknown = {(g["seed"], r["ply"]) for g in rows(WORK / "ladder.jsonl") for r in g["roots"]
               if r["before"] == r["after"] == -1 and r["proof"]["fired"] and not changed(r)}
    for seed, targets, layout in ladder_requests(cfg):
        selected = [dict(root, correct=1) for root in targets if (seed, root["ply"]) in unknown]
        if selected:
            yield seed, selected, layout


def collect(cfg, args):
    stage = args.stage
    path = WORK / f"{stage}.jsonl"
    previous = rows(path)
    resumable = stage in ("divergence", "whole")
    if not resumable and previous:
        raise ValueError(f"evidence already exists for {stage}")
    if stage == "ladder":
        requests = ladder_requests(cfg)
    elif stage == "ladder-confirm":
        requests = confirmation_requests(cfg)
    elif stage in ("controls", "smoke"):
        seed = args.seed if args.seed is not None else cfg["pilot_first_seed"]
        requests = [(seed, [], None)]
    else:
        start = cfg[f"{stage}_first_seed"]
        count = cfg["whole_first_seed"]-start if stage == "divergence" else cfg.get(
            f"{stage}_games", cfg.get(f"{stage}_blocks"))
        requests = ((seed, [], None) for seed in range(start+len(previous), start+count))
    hashes = fingerprints(cfg)
    if any(g["fingerprints"] != hashes or g["forcing_first"] != args.forcing_first for g in previous):
        raise ValueError("FX evidence inputs changed between blocks")
    points = sum(changed(root) for game in previous for root in game["roots"])
    if stage == "divergence" and points >= cfg["minimum_points"]:
        return
    spent = sum(b["seconds"] for b in rows(WORK / "blocks.jsonl") if b["stage"] == stage)
    budget = min(1140, cfg.get(f"{stage}_seconds", spent+1140)-spent)
    start = monotonic()
    deadline = start + budget - 3
    count = 0
    with ThreadPoolExecutor(max_workers=cfg["lanes"]) as pool:
        pending = iter(requests)
        while True:
            batch = [pool.submit(measure, cfg, stage, args.forcing_first, hashes, req, deadline)
                     for req in (next(pending, None) for _ in range(cfg["lanes"])) if req is not None]
            if not batch:
                break
            try:
                for task in batch:
                    row = task.result()
                    append(path, row)
                    count += 1
                    points += sum(changed(root) for root in row.get("roots", []))
                    if count % cfg["lanes"] == 0:
                        print(f"{stage} games={count} changes={points} seconds={monotonic()-start:.2f}", flush=True)
            except (TimeoutError, subprocess.TimeoutExpired):
                break
            if stage == "divergence" and points >= cfg["minimum_points"]:
                break
    seconds = monotonic()-start
    append(WORK / "blocks.jsonl", dict(stage=stage, games=count, changed=points, seconds=seconds))
    if stage == "pilot" and count:
        print(json.dumps(dict(off=timing(rows(path), "proof"), on=timing(rows(path), "other"), seconds=seconds)))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "pilot", "ladder", "ladder-confirm", "divergence",
                                         "whole", "smoke", "controls"))
    parser.add_argument("--forcing-first", action="store_true")
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    cfg = config()
    if args.stage == "build":
        build()
    else:
        collect(cfg, args)


if __name__ == "__main__":
    main()

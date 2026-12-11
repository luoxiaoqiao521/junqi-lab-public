"""Build, sample and evaluate full-visibility decision roots under the CPU lock."""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha256
from pathlib import Path
import json
import os
import platform
import random
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/mr"
PLAN = ROOT / "config/mr-move-review.json"
SOURCE = Path(__file__).with_name("review.cpp")
ENGINE = WORK / "review.exe"
DEPS = WORK / "dependencies.json"


def read(path):
    return json.loads(path.read_bytes())


def settings():
    cfg = read(PLAN)
    if (cfg["schema"] != "mr-full-v1" or cfg["pilot_roots"] != 50
            or not 0 < cfg["pilot_seconds"] <= 600 or not 0 < cfg["scan_seconds"] <= 2400
            or not 0 < cfg["max_block_seconds"] < 1200
            or not 2 <= cfg["pilot_k"] <= cfg["k_max"]
            or not 10 <= cfg["scan_min_k"] <= cfg["k_max"]
            or cfg["pilot_first_seed"] + cfg["pilot_layouts"] > cfg["scan_first_seed"]):
        raise ValueError("invalid review plan")
    return cfg


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []


def append(path, batch):
    with path.open("a", encoding="utf-8") as stream:
        for row in batch:
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def build():
    sys.path.insert(0, str(ROOT / "tools"))
    from fast_check import CORE, FLAGS, compiler_env

    WORK.mkdir(parents=True, exist_ok=True)
    env = {key.upper(): value for key, value in compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    if not cl:
        raise ValueError("MSVC cl.exe not found")
    native = settings()["policies"][0] == "v3-native"
    private = sorted((ROOT / "private/v3_native").glob("*.cpp")) if native else []
    units = (SOURCE, *CORE, *private)
    flags = (*FLAGS, "/DJQ_V3M_NATIVE") if native else FLAGS
    with TemporaryDirectory(dir=WORK) as scratch:
        subprocess.run([cl, *flags, "/O2", "/MT", "/MP", "/sourceDependencies", scratch + os.sep,
                        *map(str, units), f"/Fe:{ENGINE}"], cwd=WORK, env=env, check=True, timeout=180)
        dependencies = set(units)
        for unit in units:
            included = read(Path(scratch) / (unit.name + ".json"))["Data"]["Includes"]
            dependencies.update(path for path in map(Path, included) if path.is_relative_to(ROOT))
        manifest = [path.relative_to(ROOT).as_posix() for path in dependencies]
        DEPS.write_text(json.dumps(sorted(manifest),indent=2) + "\n",encoding="utf-8")


def fingerprint(cfg):
    sources = [PLAN, ENGINE, DEPS, Path(__file__), ROOT / cfg["rules"], ROOT / cfg["observation"],
               *(ROOT / path for path in read(DEPS))]
    return {path.relative_to(ROOT).as_posix(): digest(path) if path == ENGINE else
            sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for path in sources}


def inputs(cfg, stage, k, n, seeds, sample_seed):
    return {"stage": stage, "files": fingerprint(cfg), "k": k, "target": n,
            "sample_seed": sample_seed, "seeds": list(seeds), "python": platform.python_version()}


def capture(seed, k, roots, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        return None
    command = [ENGINE, PLAN, str(seed), str(k), *map(str, roots)]
    try:
        output = subprocess.run(command, cwd=ROOT, capture_output=True, check=True, timeout=remaining)
    except subprocess.TimeoutExpired:
        return None
    except subprocess.CalledProcessError as error:
        print(error.stderr.decode("utf-8", errors="replace"), file=sys.stderr)
        raise
    *data, game = map(json.loads, output.stdout.splitlines())
    if ([row["ply"] for row in data] != sorted(roots) or game["seed"] != seed
            or any(row["seed"] != seed or row["layout"] != game["layout"] for row in data)):
        raise ValueError("native root response differs from request")
    return game, data


def sample(games, count, seed):
    population = [(game["seed"], ply) for game in games for ply in range(game["plies"])]
    return random.Random(seed).sample(population, count)


def collect_games(directory, pool, seeds, k, deadline):
    path = directory / "games.jsonl"
    existing = {row["seed"]: row for row in rows(path)}
    pending = [seed for seed in seeds if seed not in existing]
    for seed, result in zip(pending, pool.map(lambda seed: capture(seed,k,(),deadline), pending)):
        if result:
            existing[seed] = result[0]
            append(path, (result[0],))
    return [existing[seed] for seed in seeds if seed in existing]


def collect_roots(directory, pool, games, roots, k, deadline):
    path = directory / "roots.jsonl"
    existing = {(row["seed"], row["ply"]) for row in rows(path)}
    pending = defaultdict(list)
    for seed, ply in roots:
        if (seed, ply) not in existing:
            pending[seed].append(ply)
    expected = {row["seed"]: row for row in games}
    jobs = list(pending.items())
    results = pool.map(lambda job: capture(job[0], k, job[1], deadline), jobs)
    for (seed, _), result in zip(jobs, results, strict=True):
        if result:
            game, data = result
            if game != expected[seed]:
                raise ValueError("source replay diverged")
            append(path, data)
            existing.update((row["seed"], row["ply"]) for row in data)
    return len(existing)


def run(stage, cfg, start):
    directory = WORK / stage
    directory.mkdir(exist_ok=True)
    timing = directory / "blocks.jsonl"
    used = sum(row["seconds"] for row in rows(timing))
    seconds = min(cfg[f"{stage}_seconds"] - used, cfg["max_block_seconds"])
    if seconds <= 0:
        raise ValueError("time budget exhausted")
    if stage == "pilot":
        k, n = cfg["pilot_k"], cfg["pilot_roots"]
    else:
        projection = read(WORK / "projection.json")
        k, n = projection["k"], projection["n"]
    seed = cfg[f"{stage}_first_seed"]
    count = cfg[f"{stage}_layouts"]
    sample_seed = cfg["sample_seed"] + seed
    meta = inputs(cfg,stage,k,n,range(seed, seed + count),sample_seed)
    manifest = directory / "inputs.json"
    if manifest.exists() and read(manifest) != meta:
        raise ValueError("resume inputs changed")
    if not manifest.exists():
        manifest.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    deadline = start + seconds - 3
    completed = 0
    games = []
    try:
        with ThreadPoolExecutor(max_workers=cfg["threads"]) as pool:
            games = collect_games(directory,pool,meta["seeds"],k,deadline)
            if len(games) == count:
                roots = sample(games, n, sample_seed)
                completed = collect_roots(directory,pool,games,roots,k,deadline)
    finally:
        elapsed = monotonic() - start
        append(timing, ({"seconds": elapsed, "games": len(games), "roots": completed},))
    print(json.dumps({"stage": stage, "games": len(games), "roots": completed, "target": n,
                      "k": k, "seconds": elapsed, "complete": completed == n}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "pilot", "scan"))
    args = parser.parse_args()
    if args.stage == "build":
        build()
    else:
        run(args.stage,settings(),monotonic())

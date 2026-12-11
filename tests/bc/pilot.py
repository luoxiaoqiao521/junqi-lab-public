"""Build the BC collector and record an append-only pilot panel."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/bc"
CONFIG = ROOT / "config/bc-big-capture.json"
SOURCE = Path(__file__).with_name("collect.cpp")
EXE = WORK / "collect.exe"
RAW = WORK / "pilot.jsonl"
TIMING = WORK / "pilot-timing.json"
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import CORE, FLAGS, compiler_env, key
from run_job import append, atomic, digest


def settings():
    cfg = json.loads(CONFIG.read_bytes())
    observation = json.loads((ROOT / cfg["observation"]).read_bytes())
    if (cfg["schema_version"] != 1 or cfg["delta_pp"] != 3 or
            cfg["pilot_lock_seconds"] != 600 or cfg["formal_lock_seconds"] != 2700 or
            not 0 < cfg["pilot_work_seconds"] < cfg["pilot_lock_seconds"] or
            not 0 < cfg["formal_time_fraction"] <= 1 or not 0 < cfg["confidence"] < 1 or
            not 0 < cfg["pilot_min_games"] <= cfg["pilot_max_games"] or
            not observation["own_identity_visible"] or not observation["enemy_identity_visible"] or
            observation["ally_visibility"] != "all" or observation["marshal_reveals_flag"]):
        raise ValueError("invalid BC pilot configuration")
    for field in ("lanes", "pilot_seed", "pilot_target_roots"):
        if cfg[field] <= 0:
            raise ValueError(f"invalid BC setting {field}")
    if cfg["pilot_repeats"] < 2 or not cfg["formal_k_options"] or min(cfg["formal_k_options"]) < 2:
        raise ValueError("BC requires repeated continuations")
    return cfg


def build():
    WORK.mkdir(parents=True, exist_ok=True)
    env = {name.upper(): value for name, value in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    sources = (*CORE, *sorted((ROOT / "private/v3_native").glob("*.cpp")))
    objects = [ROOT / "build/fast-check/obj" / key(src.as_posix())[:20] / (src.stem + ".obj") for src in sources]
    subprocess.run([driver, *FLAGS, "/O2", "/MT", SOURCE, *objects, f"/Fe:{EXE}"],
                   cwd=WORK, env=env, check=True, timeout=60)


def fingerprints(cfg):
    return {name: digest(path) for name, path in (
        ("rules", ROOT / cfg["rules"]), ("observation", ROOT / cfg["observation"]),
        ("config", CONFIG), ("collector", EXE), ("source", SOURCE))}


def measure(cfg, seed, deadline, pins, revision):
    started = monotonic()
    if started >= deadline:
        raise TimeoutError("BC pilot deadline reached")
    raw = subprocess.check_output([EXE, ROOT / cfg["rules"], str(seed), str(cfg["pilot_repeats"])],
                                  timeout=deadline-started, cwd=ROOT)
    *roots, game = map(json.loads, raw.splitlines())
    return dict(game, schema="BC0001", seed=seed, roots=roots, replicates=cfg["pilot_repeats"],
                revision=revision, fingerprints=pins, seconds=monotonic()-started)


def pilot(cfg):
    started = monotonic()
    deadline = started + cfg["pilot_work_seconds"]
    pins = fingerprints(cfg)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with RAW.open("xb"):
        pass
    games = paired = 0
    try:
        with ThreadPoolExecutor(max_workers=cfg["lanes"]) as pool:
            while games < cfg["pilot_max_games"]:
                first = cfg["pilot_seed"] + games
                count = min(cfg["lanes"], cfg["pilot_max_games"]-games)
                tasks = pool.map(lambda seed: measure(cfg, seed, deadline, pins, revision),
                                 range(first, first+count))
                for row in tasks:
                    append(RAW, row)
                    games += 1
                    paired += sum("v3" in root for root in row["roots"])
                print(f"BC layouts={games} paired={paired} elapsed={monotonic()-started:.2f}s", flush=True)
                if games >= cfg["pilot_min_games"] and paired >= cfg["pilot_target_roots"]:
                    break
    finally:
        atomic(TIMING, dict(games=games, paired=paired, seconds=monotonic()-started, raw_sha256=digest(RAW)))


if __name__ == "__main__":
    cfg = settings()
    if sys.argv[1:] == ["build"]:
        build()
    elif sys.argv[1:] == ["pilot"]:
        pilot(cfg)
    else:
        raise SystemExit("usage: python tests/bc/pilot.py {build|pilot}")

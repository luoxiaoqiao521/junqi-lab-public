"""Collect the SA parity panel and one append-only row per synthetic layout."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import json
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/sa"
CONFIG = ROOT / "config/sa-score-audit.json"
SOURCE = Path(__file__).with_name("collect.cpp")
EXE = WORK / "collect.exe"
ENGINE = ROOT / "build/junqi.exe"
BASE = WORK / "baseline.exe"
PROTOCOL = ROOT / "build/v3n_protocol.exe"
sys.path[:0] = [str(ROOT / "tests/v3n"), str(ROOT / "tools")]
from parity import simulated_events
from probe import FROZEN, SOURCE as PYTHON, game
from run_job import append, atomic, digest
from fast_check import CORE, FLAGS, compiler_env, key


def settings():
    cfg = json.loads(CONFIG.read_bytes())
    limits = dict(schema_version=1, parity_games=10, pilot_layouts=25, pilot_seconds=600,
                  formal_seconds=2700, alpha=.05, delta=.25, max_correlation=.9, max_vif=10)
    if any(cfg[name] != value for name, value in limits.items()) or digest(PYTHON) != FROZEN:
        raise ValueError("SA configuration or frozen Python fingerprint differs")
    for field in ("rules", "observation", "base_observation", "pilot_repeats", "block_seconds",
                  "lanes", "bootstrap_seed", "bootstrap_repeats", "dark_seed", "full_seed",
                  "pilot_seed", "discovery_seed", "confirmation_seed"):
        if not cfg[field]:
            raise ValueError(f"missing SA setting {field}")
    return cfg


def build():
    env = {name.upper(): value for name, value in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    sources = (*CORE, *sorted((ROOT / "private/v3_native").glob("*.cpp")))
    objects = [ROOT / "build/fast-check/obj" / key(src.as_posix())[:20] / (src.stem+".obj") for src in sources]
    subprocess.run([driver, *FLAGS, "/O2", "/MT", SOURCE, *objects, f"/Fe:{EXE}"],
                   cwd=WORK, env=env, check=True, timeout=60)


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []


def parity(cfg, mode, index):
    seed = cfg[f"{mode}_seed"] + index
    with TemporaryDirectory(dir=WORK) as scratch:
        folder = Path(scratch)
        if mode == "dark":
            row, before, _, mismatches = game(ENGINE, folder, mode, seed, index+1, PROTOCOL)
            after, _ = simulated_events(ENGINE, mode, seed, folder)
            assert row["result"]["kind"] != "technical" and all(row["decisions"])
            return dict(mode=mode, seed=seed, reference=before, candidate=after, mismatches=mismatches,
                        fingerprints={"rules": row["rules_sha256"], "observation": row["observation_sha256"],
                                      "python": FROZEN, "engine": digest(ENGINE), "protocol": digest(PROTOCOL)})
        logs = []
        for engine in (BASE, ENGINE):
            path = folder / f"{engine.stem}.jsonl"
            subprocess.run([engine, "simulate-full", str(seed), path, ROOT / cfg["rules"],
                            ROOT / cfg["base_observation"], "v3-native"], check=True, cwd=ROOT,
                           stdout=subprocess.DEVNULL, timeout=120)
            header, *frames = rows(path)
            assert header["policy"] == "v3-native" and frames[-1]["result"] in (1, 2, 3, 4)
            assert all(all(view == frame["truth"] for view in frame["views"]) for frame in frames)
            logs.append((digest(path), [frame["event"] for frame in frames if frame["event"]]))
        return dict(mode=mode, seed=seed, reference=logs[0][1], candidate=logs[1][1], mismatches=[],
                    logs=[item[0] for item in logs], fingerprints=fingerprints(cfg) |
                    {"baseline": digest(BASE), "engine": digest(ENGINE)})


def fingerprints(cfg):
    return {name: digest(path) for name, path in (("config", CONFIG), ("collector", EXE), ("source", SOURCE),
                                                 ("rules", ROOT / cfg["rules"]),
                                                 ("observation", ROOT / cfg["observation"]))}


def measure(cfg, stage, seed, repeats, pins, deadline):
    start = monotonic()
    if deadline <= start:
        raise TimeoutError("SA block reached its deadline")
    raw = subprocess.check_output([EXE, ROOT / cfg["rules"], str(seed), str(repeats)], timeout=deadline-start)
    *roots, end = map(json.loads, raw.splitlines())
    return dict(end, schema="SA0001", stage=stage, seed=seed, roots=roots, repeats=repeats,
                seconds=monotonic()-start, fingerprints=pins)


def collect(cfg, stage, seeds, repeats, output, deadline, heartbeat=None):
    pins = fingerprints(cfg)
    if output.exists():
        raise ValueError(f"SA refusing to overwrite {output.name}")
    with ThreadPoolExecutor(max_workers=cfg["lanes"]) as pool:
        tasks = pool.map(lambda seed: measure(cfg, stage, seed, repeats, pins, deadline), seeds)
        for index, row in enumerate(tasks, 1):
            append(output, row)
            if heartbeat:
                atomic(heartbeat, dict(completed=index))
            if index % cfg["lanes"] == 0:
                print(f"{stage} layouts={index}, budget remaining={deadline-monotonic():.1f}s", flush=True)


def main():
    cfg = settings()
    action = sys.argv[1]
    if action == "build":
        build()
    elif action == "parity":
        path = WORK / "parity.jsonl"
        if path.exists():
            raise ValueError("SA parity evidence already exists")
        requests = [(mode, index) for mode in ("full", "dark") for index in range(cfg["parity_games"])]
        with ThreadPoolExecutor(max_workers=cfg["lanes"]) as pool:
            for row in pool.map(lambda req: parity(cfg, *req), requests):
                append(path, row)
                assert row["reference"] == row["candidate"] and not row["mismatches"]
                assert "logs" not in row or len(set(row["logs"])) == 1
                print(f"PASS {row['mode']} {row['seed']} {len(row['candidate'])} plies", flush=True)
    elif action == "pilot":
        start = cfg["pilot_seed"]
        collect(cfg, action, range(start, start+cfg["pilot_layouts"]), cfg["pilot_repeats"],
                WORK / "pilot.jsonl", monotonic()+int(sys.argv[2]))
    elif action in ("discovery", "confirmation"):
        start, end, repeats, seconds = map(int, sys.argv[2:6])
        collect(cfg, action, range(start, end), repeats, Path(sys.argv[6]), monotonic()+seconds,
                Path(sys.argv[7]) if len(sys.argv)>7 else None)
    else:
        raise ValueError(f"unknown SA action {action}")


if __name__ == "__main__":
    main()

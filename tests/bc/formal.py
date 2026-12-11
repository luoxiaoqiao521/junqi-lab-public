"""Seal the preregistered BC panels with the repository block runner."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from time import sleep

from pilot import CONFIG, EXE, ROOT, SOURCE, WORK, atomic, append, digest, fingerprints, settings

NOMINATIONS = WORK / "nominations.json"
FORMAL_SOURCE = Path(__file__).resolve()


def validate(cfg):
    locked = dict(formal_layouts=1380, formal_repeats=8, retest_repeats=64,
                  retest_negative=200, retest_positive=100, retest_lock_seconds=900)
    if any(cfg[name] != value for name, value in locked.items()):
        raise ValueError("BC formal panel differs from the approved design")
    if cfg["formal_seed"] <= cfg["pilot_seed"]+cfg["pilot_max_games"]:
        raise ValueError("BC formal and pilot seeds overlap")
    if len({cfg[name] for name in ("formal_seed", "retest_seed", "bootstrap_seed", "split_seed")}) != 4:
        raise ValueError("BC requires distinct streams")


def job(cfg, mode, group, blocks, pins):
    sources = [FORMAL_SOURCE, SOURCE, CONFIG, Path(__file__).with_name("pilot.py")]
    timeout = cfg[f"{mode}_block_timeout"]
    key = f"{mode}-{group}"
    spec = dict(program=FORMAL_SOURCE.relative_to(ROOT).as_posix(), sha256=digest(FORMAL_SOURCE),
                sources=[p.relative_to(ROOT).as_posix() for p in sources],
                pins={p.relative_to(ROOT).as_posix(): digest(p) for p in pins},
                command=[mode, "{seed}", "{start}", "{stop}", "{output}", "{heartbeat}"],
                blocks=blocks, output_dir=f"build/bc/{key}", heartbeat="heartbeat.json",
                timeout_seconds=timeout, idle_seconds=min(timeout, 90),
                retries=0, min_free_bytes=100_000_000, max_isolation_rate=0,
                max_consecutive_failures=1, canary_every=1000)
    path = WORK / f"{key}.json"
    if path.exists() and json.loads(path.read_bytes()) != spec:
        raise ValueError(f"BC sealed spec differs: {key}")
    atomic(path, spec)


def prepare(cfg, mode):
    pins = [EXE, SOURCE, CONFIG, Path(__file__).with_name("pilot.py"),
            ROOT / cfg["rules"], ROOT / cfg["observation"]]
    if mode == "formal":
        block = cfg["formal_block_layouts"]
        if cfg["formal_layouts"] != 6*block or cfg["formal_block_timeout"]*6+30 > cfg["formal_lock_seconds"]:
            raise ValueError("BC formal blocks exceed lock budget")
        for group in range(3):
            blocks = [dict(seed=cfg["formal_seed"], start=index*block, stop=(index+1)*block)
                      for index in range(2*group, 2*(group+1))]
            job(cfg, mode, group, blocks, pins)
    else:
        plan = json.loads(NOMINATIONS.read_bytes())
        size = len(plan["requests"])
        block = cfg["retest_block_roots"]
        blocks = [dict(seed=cfg["retest_seed"], start=i, stop=min(i+block, size))
                  for i in range(0, size, block)]
        if block % 3 or size % 3 or len(blocks)*cfg["retest_block_timeout"]+30 > cfg["retest_lock_seconds"]:
            raise ValueError("BC retest blocks exceed proportional or lock budget")
        job(cfg, mode, 0, blocks, [*pins, NOMINATIONS])


def play(cfg, seed, pins, revision):
    raw = subprocess.check_output([EXE, ROOT / cfg["rules"], str(seed), str(cfg["formal_repeats"]), "formal"],
                                  timeout=60, cwd=ROOT)
    *roots, game = map(json.loads, raw.splitlines())
    return dict(game, schema="BC0002", seed=seed, roots=roots, replicates=cfg["formal_repeats"],
                revision=revision, fingerprints=pins)


def remeasure(cfg, stream, request, pins, revision):
    raw = subprocess.check_output([EXE, ROOT / cfg["rules"], str(request["seed"]), str(cfg["retest_repeats"]),
                                   str(request["ply"]), str(stream)], timeout=60, cwd=ROOT)
    row = json.loads(raw)
    return dict(row, schema="BC0003", seed=request["seed"], stream=stream, replicates=cfg["retest_repeats"],
                revision=revision, fingerprints=pins)


def beat(path, completed):
    # The Windows monitor can briefly hold the destination open without delete sharing.
    for attempt in range(20):
        try:
            atomic(path, dict(completed=completed))
            return
        except PermissionError:
            if attempt == 19:
                raise
            sleep(.01)


def collect(cfg, mode, stream, start, stop, output, heartbeat):
    pins = fingerprints(cfg)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if mode == "formal":
        inputs = range(stream+start, stream+stop)
        measure = lambda seed: play(cfg, seed, pins, revision)
    else:
        inputs = json.loads(NOMINATIONS.read_bytes())["requests"][start:stop]
        measure = lambda request: remeasure(cfg, stream, request, pins, revision)
    with output.open("xb"):
        pass
    with ThreadPoolExecutor(max_workers=cfg["lanes"]) as pool:
        for completed, row in enumerate(pool.map(measure, inputs), 1):
            append(output, row)
            beat(heartbeat, completed)
    if completed != stop-start:
        raise ValueError("BC block returned incomplete rows")


if __name__ == "__main__":
    cfg = settings()
    validate(cfg)
    if sys.argv[1:] in (["plan", "formal"], ["plan", "retest"]):
        prepare(cfg, sys.argv[2])
    elif len(sys.argv) == 7 and sys.argv[1] in ("formal", "retest"):
        collect(cfg, sys.argv[1], *map(int, sys.argv[2:5]), *map(Path, sys.argv[5:]))
    else:
        raise SystemExit("usage: formal.py plan MODE | MODE SEED START STOP OUTPUT HEARTBEAT")

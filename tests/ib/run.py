"""Build IB controls and collect bounded pilot evidence under the shared CPU lock."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
import json
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "build/ib"
CONFIG = HERE / "pilot.json"
GUARD = ROOT / "config/ib-intruder-bomb.json"
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import CORE, FLAGS, compiler_env, key


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def build(name, executable=None):
    WORK.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    native = sorted((ROOT / "private/v3_native").glob("*.cpp")) if name == "match" else []
    objects = [ROOT / "build/fast-check/obj" / key(src.as_posix())[:20] / (src.stem + ".obj")
               for src in (*CORE, *native)]
    subprocess.run([driver, *FLAGS, "/O2", "/MT", "/DJQ_V3M_NATIVE", HERE / f"{name}.cpp", *objects,
                    f"/Fe:{WORK / (executable or name + '.exe')}"], cwd=WORK, env=env, check=True, timeout=120)


def fingerprints(cfg):
    paths = (CONFIG, GUARD, HERE / "match.cpp", ROOT / "sim/intruder_guard.h", ROOT / cfg["rules"],
             ROOT / "config/observation.json", WORK / "match.exe")
    result = {path.relative_to(ROOT).as_posix(): digest(path) for path in paths}
    # The local pilot executable and the source it was built from stay frozen.
    if result["build/ib/match.exe"] == "3cc119d99c63e914668f0d9286df629b63265f4e55de62d9e77e2ac7727cad5d":
        from hashlib import sha256
        result["tests/ib/match.cpp"] = sha256(subprocess.check_output(
            ["git", "show", "301042b:tests/ib/match.cpp"], cwd=ROOT)).hexdigest()
    return result


def collect(cfg, stage):
    hashes = fingerprints(cfg)
    path = WORK / f"{stage}.jsonl"
    started = monotonic()
    deadline = started + cfg[stage]["seconds"]
    first = cfg[stage]["first_seed"]
    count = cfg[stage]["layouts"]

    def game(seed):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        start = monotonic()
        cmd = [WORK / "match.exe", ROOT / cfg["rules"], stage, str(seed), str(cfg["repeats"])]
        row, = map(json.loads, subprocess.check_output(cmd, cwd=ROOT, timeout=remaining).splitlines())
        return dict(row, seed=seed, schema="IB0001", stage=stage,
                    seconds=monotonic()-start, fingerprints=hashes)

    complete = 0
    with path.open("x", encoding="utf-8") as out, ThreadPoolExecutor(cfg["lanes"]) as pool:
        for start in range(first, first + count, cfg["lanes"]):
            batch = [pool.submit(game, seed) for seed in range(start, min(start+cfg["lanes"], first+count))]
            try:
                for job in batch:
                    out.write(json.dumps(job.result(), separators=(",", ":")) + "\n")
                    out.flush()
                    complete += 1
            except (TimeoutError, subprocess.TimeoutExpired):
                break
    result = dict(stage=stage, seconds=monotonic()-started, layouts=complete)
    print(json.dumps(result), flush=True)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("controls", "build", "pilot"))
    stage = parser.parse_args().stage
    if stage == "controls":
        build("controls")
        subprocess.run([WORK / "controls.exe"], check=True)
    elif stage == "build":
        build("match")
    else:
        cfg = json.loads(CONFIG.read_bytes())
        if sum(cfg[s]["seconds"] for s in ("roots", "whole")) > 585:
            raise ValueError("IB pilot budget exceeds the lock allowance")
        if any((WORK / f"{s}.jsonl").exists() for s in ("roots", "whole", "blocks")):
            raise ValueError("IB pilot output already exists")
        with (WORK / "blocks.jsonl").open("x", encoding="utf-8") as out:
            for stage in ("roots", "whole"):
                out.write(json.dumps(collect(cfg, stage)) + "\n")
                out.flush()


if __name__ == "__main__":
    main()

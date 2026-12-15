"""DO1 native pilot. Run with tools/cpu_lock.py, from the ticket worktree."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter, time_ns

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "tests/do1"
WORK = ROOT / "build/do1"
EXE = WORK / "do1.exe"
PLAN = HERE / "plan.json"
LIBRARY = ROOT / "data/derived/layout-lib/layouts.txt"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests/vf"))
sys.path.insert(0, str(HERE))
from fast_check import CORE, FLAGS, compiler_env
from measure import check_frozen, controls, pilot, probe, require


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(config):
    require(digest(LIBRARY) == "cbe65b2796a5d9ca8ebf63333046b7e6c3468cc404f192a48be7886c79265346",
            "layout asset pin")
    require(json.loads((ROOT / config["value_file"]).read_bytes())["layout_library"] ==
            LIBRARY.relative_to(ROOT).as_posix(), "dealer mismatch")
    require(config["pilot_deals"] == 20 and config["screen_cap"] == 200 and config["nodes"] > 0 and
            config["pilot_seed"] + config["screen_cap"] <= config["probe_seed"] and
            config["probe_seed"] + config["probe_reserve"] <= config["isolation_seed"], "panel config")
    require(json.loads((ROOT / config["proof_file"]).read_bytes())["timeout_ms"] == 0, "wall clock proof")
    controls()


def inputs(config):
    paths = [*HERE.glob("*.h"), *HERE.glob("*.cpp"), *HERE.glob("*.py"), Path(__file__).resolve(),
             ROOT / "tests/bd1/predict.h", ROOT / "tests/vf/estimate.py"]
    for folder in ("core", "observe", "sim", "belief", "private/v3_native"):
        paths.extend(p for p in (ROOT / folder).glob("*") if p.suffix in (".h", ".cpp"))
    stamp = hashlib.sha256()
    for p in sorted(paths):
        stamp.update(p.relative_to(ROOT).as_posix().encode())
        stamp.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return dict(source=stamp.hexdigest(), plan=digest(PLAN), library=digest(LIBRARY),
                **{k: digest(ROOT / v) for k, v in config.items() if k.endswith("_file")})


def build():
    WORK.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    native = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    require(driver and native, "native v3 and MSVC required")
    subprocess.run([driver, *FLAGS, "/MP4", "/O2", "/MT", "/I" + str(ROOT / "core"),
                    HERE / "probe.cpp", *CORE, *native, f"/Fe:{EXE}", "/link", "/STACK:8388608"],
                   cwd=WORK, env=env, check=True, timeout=180)


def native(stage, *args):
    run = subprocess.run([EXE, stage, *map(str, args)], cwd=ROOT, text=True, stdout=subprocess.PIPE,
                         timeout=840)
    if run.returncode:
        print("Incomplete native batch, rows =", len(run.stdout.splitlines()), flush=True)
        run.check_returncode()
    return [json.loads(line) for line in run.stdout.splitlines()]


def play(output, config):
    def batch(start):
        meta, *rows = native("pilot", start, start+5)
        require(meta == output["metadata"], "arm or split drift")
        return rows

    start_time = perf_counter()
    games = []
    ledger = WORK / f"pilot-{time_ns()}.jsonl"
    with ledger.open("x", encoding="utf-8") as log, ThreadPoolExecutor(max_workers=4) as pool:
        header = dict(output, seeds=config["pilot_seed"], dealer="v5::deal", stage="pilot")
        log.write(json.dumps(header)+"\n")
        for rows in pool.map(batch, range(0, 20, 5)):
            for row in rows:
                log.write(json.dumps(dict(seq=len(games), seed=config["pilot_seed"]+row["deal"], **row))+"\n")
                games.append(row)
            log.flush()
            print("Paired deals logged", len(games)//2, flush=True)
    output["pilot"] = pilot(games, config)
    output["pilot_seconds"] = perf_counter()-start_time
    output["ledger_sha256"] = digest(ledger)
    output["gates"]["pilot"] = True
    check_frozen(output, config)
    require(inputs(config) == output["hashes"], "source changed during play")
    print("Local aggregates", ledger.name, flush=True)
    (WORK / "summary.json").write_text(json.dumps(output, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("probe", "test", "pilot", "verify"), default="verify")
    args = parser.parse_args()
    os.chdir(ROOT)
    config = json.loads(PLAN.read_bytes())
    validate(config)
    hashes = inputs(config)
    build()
    evidence, *rows = native("probe" if args.stage in ("probe", "pilot") else "test")
    require(evidence["isolation"] == 16, "isolation")
    output = dict(schema="DO1-B-1", gates={"configuration": True, "isolation": True}, metadata=evidence,
                  hashes=hashes, budget=config["nodes"], exe=digest(EXE))
    if args.stage in ("probe", "pilot"):
        output["probe"] = probe(rows, config)
        output["gates"]["probe"] = True
        print("Feasibility passed", json.dumps(output["probe"]), flush=True)
    if args.stage == "pilot":
        play(output, config)
    if args.stage == "verify":
        frozen = json.loads((HERE / "evidence.json").read_bytes())
        require(frozen["hashes"] == hashes and frozen["metadata"] == evidence and
                frozen["budget"] == output["budget"], "frozen inputs differ")
        check_frozen(frozen, config)
        output.update(probe=frozen["probe"], pilot=frozen["pilot"], recorded_exe=frozen["exe"])
        output["gates"].update(probe=True, pilot=True)
    print(json.dumps(output))


if __name__ == "__main__":
    main()

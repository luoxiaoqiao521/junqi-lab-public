"""Run the preregistered IB formal blocks with independent CPU lock holds."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic

from run import HERE, ROOT, WORK, GUARD, build, digest, read

CONFIG = HERE / "formal.json"
EVIDENCE = WORK / "formal"
ENGINE = WORK / "match-formal.exe"
PROGRAM = Path(__file__).resolve()
TICKET = ROOT / "docs/TICKET_IB.md"
GUARD_CODE = ROOT / "sim/intruder_guard.h"
OBS = ROOT / "config/observation.json"


def config():
    cfg = json.loads(CONFIG.read_bytes())
    jobs = cfg["jobs"]
    assert len(jobs)==len({j["name"] for j in jobs}) and cfg["repeats"]==3 and cfg["native_repeats"]==1
    assert sum(j["seconds"]+6 for j in jobs)<=2700 and max(j["seconds"] for j in jobs)<1190
    fresh = set(range(7100001, 7100401))
    for name in ("roots", "whole"):
        fresh.update(g["seed"] for g in read(WORK / f"{name}.jsonl"))
    for job in jobs:
        seeds = set(range(job["seed"], job["seed"]+job["layouts"]))
        assert seeds and seeds.isdisjoint(fresh) and job["seconds"]>0
        fresh.update(seeds)
    frozen = subprocess.check_output(["git", "show", f"{cfg['pilot_commit']}:sim/intruder_guard.h"], cwd=ROOT)
    assert frozen.replace(b"\r\n", b"\n")==GUARD_CODE.read_bytes().replace(b"\r\n", b"\n")
    return cfg


def rel(path):
    return path.relative_to(ROOT).as_posix()


def fingerprints(cfg):
    paths = (CONFIG, PROGRAM, TICKET, ENGINE, HERE / "match.cpp", GUARD_CODE, GUARD, OBS, ROOT / cfg["rules"])
    return {rel(path): digest(path) for path in paths}


def run_block(cfg, job, output, heartbeat):
    started = monotonic()
    deadline = started + job["seconds"] - 3
    hashes = fingerprints(cfg)
    stage = "roots-distance" if job["stage"]=="roots" else "whole"

    def game(seed):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        args = [ENGINE, ROOT / cfg["rules"], stage, str(seed), str(cfg["repeats"])]
        row = json.loads(subprocess.check_output(args, cwd=ROOT, timeout=remaining))
        row.pop("guard_ns", None)
        for root in row.get("roots", []):
            root.pop("native_ns", None)
            root.pop("heuristic_ns", None)
        return dict(row, schema="IB0002", stage=job["stage"], block=job["name"], seed=seed, fingerprints=hashes)

    completed = 0
    with output.open("x", encoding="utf-8", newline="\n") as out, ThreadPoolExecutor(cfg["lanes"]) as pool:
        first, stop = job["seed"], job["seed"]+job["layouts"]
        for start in range(first, stop, cfg["lanes"]):
            batch = [pool.submit(game, seed) for seed in range(start, min(stop, start+cfg["lanes"]))]
            try:
                for trial in batch:
                    out.write(json.dumps(trial.result(), sort_keys=True, separators=(",", ":"))+"\n")
                    completed += 1
            except (TimeoutError, subprocess.TimeoutExpired):
                break
            out.flush()
            heartbeat.write_text(json.dumps(dict(completed=completed)), encoding="utf-8")
    if not completed:
        raise RuntimeError("no completed IB layouts")


def spec_for(cfg, job):
    hashes = fingerprints(cfg)
    return dict(program=rel(PROGRAM), sha256=hashes.pop(rel(PROGRAM)),
                sources=[rel(p) for p in (HERE / "run.py", HERE / "match.cpp", CONFIG, TICKET, GUARD, GUARD_CODE)],
                pins=hashes, command=["block", job["name"], "{output}", "{heartbeat}"],
                blocks=[dict(seed=job["seed"], start=0, stop=job["layouts"])],
                output_dir=rel(EVIDENCE / job["name"]), heartbeat="heartbeat.json", idle_seconds=50,
                timeout_seconds=job["seconds"]+2, retries=0, min_free_bytes=64*1024*1024,
                max_isolation_rate=0, max_consecutive_failures=1, canary_every=2)


def launch(cfg):
    EVIDENCE.mkdir(exist_ok=True)
    for job in cfg["jobs"]:
        spec = spec_for(cfg, job)
        spec_path = EVIDENCE / f"{job['name']}.json"
        if spec_path.exists():
            assert json.loads(spec_path.read_bytes())==spec
        else:
            with spec_path.open("x", encoding="utf-8") as file:
                json.dump(spec, file, indent=2)
        print(f"IB formal {job['name']} lock request", flush=True)
        subprocess.run([sys.executable, ROOT / "tools/cpu_lock.py", "--", sys.executable,
                        ROOT / "tools/run_job.py", spec_path], cwd=ROOT, check=True)
        print(f"IB formal {job['name']} sealed", flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "run", "block"))
    parser.add_argument("job", nargs="?")
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("heartbeat", nargs="?", type=Path)
    args = parser.parse_args()
    cfg = config()
    if args.command=="build":
        build("match", ENGINE.name)
    elif args.command=="run":
        launch(cfg)
    else:
        job = next(j for j in cfg["jobs"] if j["name"]==args.job)
        run_block(cfg, job, args.output, args.heartbeat)


if __name__ == "__main__":
    main()

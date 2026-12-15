"""Single entry point. Each expensive command is a separate CPU lock block."""
import argparse
import os
import subprocess
import sys
import time
from records import ROOT, OUT, C, rows, append, invoke, metadata

STEPS = {"fifth", "fourth", "third", "second", "cycle", "build", "probe", "replay", "measure", "mine", "supplement", "confirm", "proof", "example",
         "summary", "trial", "fast", "full", "verify"}


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=sorted(STEPS))
    parser.add_argument("--candidate")
    parser.add_argument("--id")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--timed", action="store_true")
    parser.add_argument("--odds", type=int, default=1, help="champion node multiplier")
    parser.add_argument("--audit", action="store_true", help="also sample 400 fresh pairs")
    a = parser.parse_args()
    if a.step == "trial" and not (a.candidate and a.id and a.seed):
        parser.error("trial needs --id --candidate --seed")
    return a


def run(a):
    from build import build
    from checks import run as check
    from diagnostics import example
    from library import probe, mine, supplement, confirm, proof
    from measure import bins, sequential, evidence
    from records import generate, references
    from ladder import start, run_trial
    from summary import summarize
    if a.step == "build":
        build()
        return 0
    if a.step in ("fast", "full"):
        return check(a.step == "fast")
    metadata()
    invoke("check")
    if a.step == "replay":
        stop = sequential("S", bins(references("v4").values()))["pairs"]
        for name in ("aa", "reproduction"):
            generate(name, stop)
    elif a.step == "measure":
        append(OUT / "measurement.jsonl", [dict(evidence(), seed=C["simulation"]["seed"],
               event=sum(1 for _ in rows(OUT / "measurement.jsonl")))])
    elif a.step == "trial":
        if C["rules"] != "config/ruleset-selfplay-cw-v2.json":
            raise ValueError("candidate trials require the stage 2 ruleset")
        started = time.monotonic()
        trial = start(a.id, a.candidate, a.seed, a.timed, a.odds, a.audit)
        if not run_trial(trial, started):
            log = OUT / ("trial-"+a.id) / "blocks.jsonl"
            append(log, [dict(seed=a.seed, event=sum(1 for _ in rows(log)), seconds=time.monotonic()-started)])
            print("Incomplete stage, resume using the same arguments.")
            return 3
    elif a.step == "verify":
        return subprocess.call([sys.executable, "tests/verify/fg-forge.py"])
    else:
        {"probe": probe, "mine": mine, "supplement": supplement, "confirm": confirm, "proof": proof,
         "example": example, "summary": summarize}[a.step]()
    return 0


if __name__ == "__main__":
    os.chdir(ROOT)
    args = arguments()
    if args.step == "fifth":
        if args.id not in ("prepare","screen","confirm","sealed","carry"):
            sys.exit("fifth needs --id prepare, screen, confirm, sealed or carry")
        sys.exit(subprocess.call([sys.executable,"tests/forge/block.py",sys.executable,
                                  "tests/forge/fifth.py",args.id],env=dict(os.environ,FG_RUN="rv2-cycle5")))
    if args.step == "fourth":
        from fourth import launch
        sys.exit(launch())
    if args.step == "third":
        if os.environ.get("FG_RUN")!="rv2-hour3":
            sys.exit("third cycle archived at revision afffcfa")
        from third import launch
        sys.exit(launch())
    if args.step == "second":
        if os.environ.get("FG_RUN")!="rv2-hour2":
            sys.exit("second cycle archived at revision 1ba3574")
        from second import launch
        sys.exit(launch())
    if args.step == "cycle":
        if os.environ.get("FG_RUN")!="rv2-hour1":
            sys.exit("first cycle archived at revision 9fb8d98")
        from cycle import launch
        sys.exit(launch())
    if args.step not in ("build", "fast", "full", "verify") and C["rules"] != "config/ruleset-selfplay-cw.json":
        sys.exit("use cycle for rules v2")
    if "FG_DEADLINE" not in os.environ:
        sys.exit(subprocess.call([sys.executable, "tests/forge/block.py", sys.executable, *sys.argv]))
    sys.exit(run(args))

"""Verify the two frozen v3 panels with the production focal selector."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]

from c2_paired_evidence import Peer, labels, paired_interval, save
from chain_h_t1_regenerate import PANEL, PANEL_SHA, POLICY, load_trace, trace_path
from p0_3c_certified_paired import PRIOR, PRIOR_HASH, PROFILES
from run_job import digest, seals
from t1_live_panel import SETTLEMENT, setup

WORK = ROOT / "build/w1b-panel"
ENGINE = WORK / "c2_evidence_match.exe"
JOB = WORK / "job-spec.json"
FROZEN_TRACE_SHA = "d0db29eb1852022dfedee25adf1bb8cceb1896351f44574415b359c4391ba463"


def plan():
    locked, _ = setup()
    if digest(PANEL) != PANEL_SHA or digest(PRIOR) != PRIOR_HASH:
        raise ValueError("W1b frozen comparison inputs differ")
    references = {(row["profile"], row["seed"], row["focal"]): row for row in
                  map(json.loads, PANEL.read_bytes().splitlines()) if row["policy"] == POLICY}
    paths = [trace_path(profile, seed, focal) for profile in PROFILES
             for seed in locked["seeds"] for focal in range(4)]
    if len(references) != 632 or sha256(b"".join(bytes.fromhex(digest(path)) for path in paths)).hexdigest() != FROZEN_TRACE_SHA:
        raise ValueError("W1b sealed trace inputs differ")
    return locked["seeds"], references


def replay(profile, seed, focal, folder):
    frozen = load_trace(trace_path(profile, seed, focal))
    command = [str(ENGINE), "--live-audit", str(ROOT / "config" / PROFILES[profile]),
               str(seed), str(focal), POLICY, str(PRIOR)]
    ref = Peer(command, folder)
    try:
        init = ref.exchange(timeout=10)
        if (init["type"], init["first_actor"]) != ("init", frozen["first"]):
            raise ValueError("W1b opening/first differs")
        for i, event in enumerate(frozen["events"]):
            message = ref.exchange(timeout=10)
            if event[1] != focal:
                if (message.get("actor"), message.get("ply")) != (event[1], i):
                    raise ValueError("W1b replay external turn differs")
                ref.exchange(dict(episode=1, ply=i, move=event[2:4]), reply=False)
                message = ref.exchange(timeout=10)
            if message.get("event") != event:
                raise ValueError(f"W1b first trajectory difference at {profile}/{seed}/{focal}/{i}")
        end = ref.exchange(timeout=10)
        if end.get("type") != "end" or any(end[name] != frozen[name] for name in SETTLEMENT
                                           if name not in ("first", "decisions")):
            raise ValueError("W1b replay settlement differs")
        if ref.process.wait(timeout=5) or end["live_audit"]["violations"]:
            raise ValueError("W1b replay isolation or referee shutdown failed")
    finally:
        ref.close()
    return dict(profile=profile, seed=seed, focal=focal, plies=frozen["plies"], result=labels(frozen)[0])


def worker(args):
    profile = tuple(PROFILES)[args.profile]
    rules = ROOT / "config" / PROFILES[profile]
    if not rules.is_file():
        raise ValueError("W1b rule profile is missing")
    rows = []
    for focal in range(4):
        rows.append(replay(profile, args.seed, focal, args.output.parent))
        save(args.heartbeat, {"completed": len(rows)})
    save(args.output, rows)


def prepare():
    seeds, _ = plan()
    spec = dict(program="tests/w1b/panel.py", sha256=digest(Path(__file__)),
                sources=["sim/immediate_win.h", "sim/decision.h", "tests/c2_evidence_match.cpp"],
                pins={path.relative_to(ROOT).as_posix(): digest(path) for path in (ENGINE, PANEL, PRIOR)},
                blocks=[dict(seed=seed, start=profile, stop=profile+1) for profile in range(2) for seed in seeds],
                command=["block", "{seed}", "{start}", "{output}", "{heartbeat}"],
                output_dir="build/w1b-panel/job", heartbeat="heartbeat.json", timeout_seconds=180,
                idle_seconds=90, retries=0, min_free_bytes=64*1024*1024, max_isolation_rate=0,
                max_consecutive_failures=1, canary_every=79)
    save(JOB, spec)


def summarize():
    seeds, references = plan()
    job = WORK / "job"
    artifacts, _ = seals(job / "manifest.jsonl", 158)
    result = {}
    for profile_index, profile in enumerate(PROFILES):
        delta, plies, outcomes = [], 0, Counter()
        for offset, seed in enumerate(seeds):
            index = profile_index*79 + offset
            path = job / f"block-{index:06d}.bin"
            if digest(path) != artifacts[index]:
                raise ValueError("W1b panel result seal differs")
            rows = json.loads(path.read_bytes())
            if len(rows) != 4:
                raise ValueError("W1b panel block lacks all focal seats")
            for seat, row in enumerate(rows):
                reference = references[profile, seed, seat]
                if row != dict(profile=profile, seed=seed, focal=seat, plies=reference["plies"],
                               result=labels(reference)[0]):
                    raise ValueError("W1b block differs from sealed baseline")
                outcomes[row["result"]] += 1
                plies += row["plies"]
            # Equal full trajectories couple even the unknown payoff of a truncated leg.
            delta.append(0.0)
        result[profile] = dict(blocks=len(delta), legs=sum(outcomes.values()), plies=plies,
                               outcomes=outcomes, difference_pp=100*mean(delta),
                               interval_pp=[100*limit for limit in paired_interval(delta)])
    print(json.dumps(result, sort_keys=True))
    if any(row["interval_pp"][0]<-1 for row in result.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("prepare")
    sub.add_parser("summarize")
    block = sub.add_parser("block")
    block.add_argument("seed", type=int)
    block.add_argument("profile", type=int, choices=range(2))
    block.add_argument("output", type=Path)
    block.add_argument("heartbeat", type=Path)
    options = parser.parse_args()
    if options.mode=="block":
        worker(options)
    elif options.mode=="prepare":
        prepare()
    else:
        summarize()

"""Checkpointed, time-boxed divergence trials for two registered native policies."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import clockwise_probe as probe
import rt2_followup as follow
from rt2_design import read
from rt2_variant_harness import Game, NATIVE, ROOT, WORK, build

rt = probe.rt


def arm(policy, config, prior):
    return dict(policy=policy, config=str(config.resolve()) if config else "-", prior=str(prior.resolve()) if prior else "-")


def spec_for(control, candidate, lineup, prefix=False, branch=None):
    return dict(control=control, candidate=candidate, prefix_only=prefix, branch=branch,
                companion=arm(NATIVE.get(lineup, rt.STUDENT), None, rt.PRIOR))


def lineage(control, candidate):
    files = [WORK / "variant_harness.exe", ROOT / "sim/rollout_teacher.h",
             ROOT / "config" / probe.RULES, ROOT / "config/observation.json",
             *[Path(__file__).with_name(name) for name in (
                 "variant_match.cpp", "rt2_variant_harness.py", "rt2_variant_trial.py")]]
    files.extend(Path(spec[key]) for spec in (control, candidate) for key in ("config", "prior") if spec[key] != "-")
    return {str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path): rt.digest(path)
            for path in dict.fromkeys(files)}


def lock_inputs(directory, control, candidate, lineup, seeds, mode):
    path = directory / "inputs.json"
    manifest = dict(schema="rt2-divergences-v1", files=lineage(control, candidate),
                    control=control, candidate=candidate, lineup=lineup, seeds=seeds, mode=mode,
                    repeats=follow.REPEATS, v3_sha256=rt.V3, prior_sha256=rt.PRIOR_HASH)
    if not path.is_file():
        rt.save(path, manifest)
    elif read(path) != manifest:
        raise ValueError("variant inputs differ on resume")
    return rt.digest(path)


def shadow_leg(seed, focal, lineup, control, candidate, directory, prefix=False):
    path = directory / "specs" / f"{seed}-{focal}-shadow.json"
    rt.save(path, spec_for(control, candidate, lineup, prefix))
    game = Game(seed, focal, path, lineup)
    row = game.run()
    row["events"] = game.events
    row["events_sha256"] = sha256(json.dumps(game.events, separators=(",", ":")).encode()).hexdigest()
    return row


def decisive_reply(game, ply, focal, result):
    if result not in (1, 2) or len(game.events) <= ply + 1:
        return "no_reply"
    relation = (game.events[-1][1] - focal) % 4
    return ("focal_later", "enemy_previous", "partner", "enemy_next")[relation]


def branch_leg(seed, focal, ply, repeat, branch_arm, directory, shadow, points, control, candidate):
    root, trajectory = points[seed, focal, ply], shadow[seed, focal]
    prefix = trajectory["events"][:ply]
    lineup, forced = trajectory["companions"], root[branch_arm]
    path = directory / "specs" / f"{seed}-{focal}-{ply}-{repeat}-{branch_arm}.json"
    branch = dict(prefix=[event[2:4] for event in prefix], forced=forced, repeat=repeat)
    rt.save(path, spec_for(control, candidate, lineup, branch=branch))
    game = Game(seed, focal, path, lineup)
    output = game.run()
    if (game.events[:ply] != prefix or game.events[ply][1:4] != [focal, *forced] or
            output["opening"] != trajectory["opening"] or output["first"] != trajectory["first"]):
        raise ValueError("variant continuation replay differs")
    trajectory_hash = sha256(json.dumps(game.events, separators=(",", ":")).encode()).hexdigest()
    return dict(output, ply=ply, repeat=repeat, arm=branch_arm, events_sha256=trajectory_hash,
                reply=decisive_reply(game, ply, focal, output["result"]))


def collect(directory, seeds, lineup, control, candidate, fingerprint):
    def discover(seed, focal):
        desk = lineup if lineup != "mixed" else ("t1", "heuristic-3-all")[(seed+focal) % 2]
        return shadow_leg(seed, focal, desk, control, candidate, directory)

    keys = [(seed, focal) for seed in seeds for focal in range(4)]
    shadow = follow.run_queue(directory / "shadow.jsonl", ("seed", "focal"), keys, discover, fingerprint)
    points = follow.changed(shadow)
    branches = [(*key, i, arm) for key in sorted(points) for i in range(follow.REPEATS) for arm in ("old", "new")]
    def pair(*key):
        return branch_leg(*key, directory, shadow, points, control, candidate)
    return follow.run_queue(directory / "branch.jsonl", ("seed", "focal", "ply", "repeat", "arm"),
                            branches, pair, fingerprint)


def timing(directory, pot, seconds, lineup, control, candidate, fingerprint, heartbeat):
    start = perf_counter()
    holds = []
    path = directory / "batches.jsonl"
    if path.is_file():
        holds = [json.loads(line) for line in path.read_bytes().splitlines()]
    if any(hold["fingerprint"] != fingerprint for hold in holds):
        raise ValueError("time-box evidence fingerprint differs")
    completed = holds[-1]["layouts"] if holds else 0
    estimate = max((hold["seconds"] / hold["new"] for hold in holds), default=110)
    wall_left = seconds - sum(hold["seconds"] for hold in holds)
    while completed < len(pot):
        elapsed = perf_counter() - start
        batch = min(3, len(pot)-completed, int((wall_left-elapsed-45) / estimate))
        if batch < 1:
            break
        checkpoint = perf_counter()
        collect(directory, pot[:completed+batch], lineup, control, candidate, fingerprint)
        completed += batch
        duration = perf_counter()-checkpoint
        estimate = max(estimate, duration / batch)
        rt.append_jsonl(path, dict(fingerprint=fingerprint, layouts=completed, new=batch, seconds=duration))
        if heartbeat:
            rt.save(heartbeat, dict(completed=completed))
    duration = seconds - wall_left + perf_counter() - start
    summary = dict(layouts=completed, seconds=duration, budget_seconds=seconds, fingerprint=fingerprint)
    rt.save(directory / "timing.json", summary)
    return summary


def prefix_diagnostic(directory, control, candidate):
    seed_seats = [(s, f) for s in probe.PROBE_SEEDS for f in range(4)]
    fingerprint = lock_inputs(directory, control, candidate, "v3", list(probe.PROBE_SEEDS), "prefix")
    original = rt.records(probe.WORK / "probe-prefix.jsonl")
    def diagnostic(s, f):
        row = shadow_leg(s, f, "v3", control, candidate, directory, prefix=True)
        if row["events_sha256"] != original[s, f, rt.TEACHER]["events_sha256"]:
            raise ValueError("variant prefix changed the original T1/v3 trajectory")
        return row
    rows = follow.run_queue(directory / "shadow.jsonl", ("seed", "focal"),
                           seed_seats, diagnostic, fingerprint)
    total = Counter(root["empty"] for row in rows.values() for root in row["rt"])
    if sum(total.values()) != 480:
        raise ValueError("variant prefix gate root denominator differs")
    result = dict(empty=total[1], roots=480, passed=total[1]/480<.05, fingerprint=fingerprint)
    rt.save(directory / "prefix.json", result)
    return result


def seed_pool(start):
    return list(range(start, start + 120))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "screen", "decision", "prefix"))
    parser.add_argument("--name")
    parser.add_argument("--start", type=int)
    parser.add_argument("--minutes", type=int)
    parser.add_argument("--heartbeat", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--baseline-policy", default=rt.STUDENT)
    parser.add_argument("--baseline-config", type=Path)
    parser.add_argument("--baseline-prior", type=Path, default=rt.PRIOR)
    parser.add_argument("--candidate-policy", default=rt.TEACHER)
    parser.add_argument("--candidate-config", type=Path)
    parser.add_argument("--candidate-prior", type=Path, default=rt.PRIOR)
    args = parser.parse_args()
    probe.configure()
    if args.mode=="build":
        build()
        return
    rt.WORK, rt.EXE = WORK, WORK / "variant_harness.exe"
    if not args.name or Path(args.name).name!=args.name:
        parser.error("a local nonempty run name is required")
    directory = WORK / args.name
    (directory / "specs").mkdir(parents=True, exist_ok=True)
    control = arm(args.baseline_policy, args.baseline_config, args.baseline_prior)
    candidate = arm(args.candidate_policy, args.candidate_config, args.candidate_prior)
    if args.mode == "prefix":
        print(json.dumps(prefix_diagnostic(directory, control, candidate)), flush=True)
        return
    if args.start is None or args.minutes not in (15, 18):
        parser.error("trial requires a fresh start seed and a 15- or 18-minute time box")
    lineup = "mixed" if args.mode == "screen" else "v3"
    seeds = seed_pool(args.start)
    fingerprint = lock_inputs(directory, control, candidate, lineup, seeds, args.mode)
    summary = timing(directory, seeds, args.minutes*60, lineup, control, candidate, fingerprint, args.heartbeat)
    if args.output:
        rt.save(args.output, summary)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()

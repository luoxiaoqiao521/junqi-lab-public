"""Run one preregistered NB segment under the repository CPU lock."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import json
import subprocess
import sys
from time import perf_counter

from build import ROOT, WORK

sys.path.insert(0, str(ROOT / "tests/rt"))
import rt2_variant_trial as trial
from rt2_variant_harness import Game, rt


CONFIG = ROOT / "config/nb-native-baseline.json"
PROFILES = {
    "dark": ("ruleset-selfplay-cw.json", "observation.json"),
    "reveal": ("ruleset-selfplay-reveal-cw.json", "observation-reveal.json"),
}
NATIVE = "v3-native"
STUDENT = "flag-route-belief"


def config():
    plan = read(CONFIG)
    if (plan["schema"] != "nb-native-baseline-v1" or plan["screen"]["repeats"] != trial.follow.REPEATS
            or plan["seconds_per_segment"] != 900 or plan["diagnostic"]["games_per_profile"] != 100
            or (plan["diagnostic"]["depth"], plan["diagnostic"]["nodes"]) != (5, 25000)):
        raise ValueError("experiment configuration differs from the ticket")
    return plan


def read(path):
    return json.loads(path.read_bytes())


def inputs(segment):
    executable = "evaluator" if segment == "screen" else segment
    paths = [CONFIG, WORK / f"{executable}.exe", ROOT / "build/junqi.exe",
             *Path(__file__).resolve().parent.glob("*.py")]
    for profile_files in PROFILES.values():
        paths.extend(ROOT / "config" / name for name in profile_files)
    if segment == "screen":
        paths.extend(ROOT / "tests/rt" / name for name in
                     ("variant_match.cpp", "rt2_variant_trial.py", "rt2_screen_stats.py"))
        paths.append(WORK / "evaluator.cpp")
    else:
        paths.extend((ROOT / "sim/tactical_search.h", ROOT / "tests/nb/diagnostic.cpp"))
    return dict(schema="nb-evidence-v1", segment=segment,
                files={p.relative_to(ROOT).as_posix(): rt.digest(p) for p in paths},
                frozen_v3=rt.V3, c3_prior=rt.PRIOR_HASH)


def native_game_class(deadline):
    class NativeGame(Game):
        def run(self):
            start = perf_counter()
            output = capture(self.command, deadline)
            packets = list(map(json.loads, output.splitlines()))
            header, end = packets[0], packets[-1]
            if (header["type"] != "init" or header["rules"] != self.expected_rules
                    or "own_openings" in header or end["type"] != "end"):
                raise ValueError("RT2 native referee framing changed")
            for row in packets[1:-1]:
                if row["type"] == "step" and row["event"][0] == len(self.events) + 1:
                    self.events.append(row["event"])
                elif row["type"] == "rt" and row["ply"] == len(self.events):
                    self.roots.append(row)
                else:
                    raise ValueError("RT2 native referee sequence changed")
            if end["plies"] != len(self.events) or self.events[0][1] != header["first_actor"]:
                raise ValueError("RT2 native referee did not settle")
            counts = Counter(row[1] for row in self.events)
            return dict(end, **self.identity, first=header["first_actor"], rt=self.roots,
                        decisions=[counts[i] for i in range(4)], seconds=perf_counter() - start)
    return NativeGame


def capture(command, deadline):
    remaining = deadline - perf_counter()
    if remaining <= 0:
        raise subprocess.TimeoutExpired(command, 0)
    completed = subprocess.run(command, cwd=WORK, capture_output=True, timeout=remaining)
    if completed.returncode:
        lines = (completed.stderr or completed.stdout).splitlines()
        tail = (lines[-1] if lines else b"")[:500].decode(errors="replace")
        raise RuntimeError(f"harness failed ({completed.returncode}): {tail}")
    return completed.stdout


def block(seed, directory, pool, control):
    old = trial.arm(NATIVE, None, None)
    new = trial.arm(STUDENT, None, rt.PRIOR)
    start = perf_counter()
    games = pool.map(lambda focal: trial.shadow_leg(seed, focal, NATIVE, old, new, directory), range(4))
    shadow = {(seed, focal): game for focal, game in enumerate(games)}
    points = trial.follow.changed(shadow)
    keys = [(*point, repeat, arm) for point in sorted(points)
            for repeat in range(trial.follow.REPEATS) for arm in ("old", "new")]
    branches = list(pool.map(lambda key: trial.branch_leg(*key, directory, shadow, points, old, new), keys))
    treatment_seconds = perf_counter() - start
    zero = {}
    control_rows = []
    if control:
        control_dir = directory / "control"
        games = pool.map(lambda focal: trial.shadow_leg(seed, focal, NATIVE, old, old, control_dir), range(4))
        zero = {(seed, focal): game for focal, game in enumerate(games)}
        for key, game in zero.items():
            if not game["rt"]:
                continue
            root = game["rt"][0]
            point = (*key, root["ply"])
            control_rows.extend(pool.map(lambda arm: trial.branch_leg(
                *point, 0, arm, control_dir, zero, {point: root}, old, old), ("old", "new")))
    return dict(seed=seed, shadow=list(shadow.values()), control=list(zero.values()),
                branches=branches, control_branches=control_rows, treatment_seconds=treatment_seconds)


def screen(directory, plan, deadline, fingerprint):
    rt.EXE, rt.WORK = WORK / "evaluator.exe", WORK
    trial.Game = native_game_class(deadline)
    trial.probe.configure()
    rt.EXE, rt.WORK = WORK / "evaluator.exe", WORK
    (directory / "specs").mkdir()
    (directory / "control/specs").mkdir(parents=True)
    spec = plan["screen"]
    complete = 0
    with ThreadPoolExecutor(max_workers=plan["lanes"]) as pool:
        for seed in range(spec["first_seed"], spec["first_seed"] + spec["layouts"]):
            if deadline - perf_counter() < 20:
                break
            start = perf_counter()
            try:
                row = block(seed, directory, pool, complete < spec["control_layouts"])
            except subprocess.TimeoutExpired:
                print("screen: stopped at layout boundary", flush=True)
                break
            row.update(seconds=perf_counter() - start, evidence_sha256=fingerprint)
            rt.append_jsonl(directory / "runs.jsonl", row)
            complete += 1
            print(f"screen layout={complete} seed={seed} continuations={len(row['branches'])} "
                  f"seconds={row['seconds']:.2f}", flush=True)
    return complete


def diagnostic(directory, plan, deadline, fingerprint):
    spec = plan["diagnostic"]
    requests = [(profile, spec[f"{profile}_first_seed"] + index)
                for index in range(spec["games_per_profile"]) for profile in PROFILES]

    def game(profile, seed):
        rules = ROOT / "config" / PROFILES[profile][0]
        command = [str(WORK / "diagnostic.exe"), str(rules), str(seed),
                   str(spec["depth"]), str(spec["nodes"]), str(spec["ply_bucket"])]
        row = json.loads(capture(command, deadline))
        if row["seed"] != seed:
            raise ValueError("wrong diagnostic seed")
        return dict(row, profile=profile, evidence_sha256=fingerprint)

    complete = 0
    with ThreadPoolExecutor(max_workers=plan["lanes"]) as pool:
        jobs = [pool.submit(game, *key) for key in requests]
        for job in as_completed(jobs):
            try:
                row = job.result()
            except subprocess.TimeoutExpired:
                continue
            rt.append_jsonl(directory / "runs.jsonl", row)
            complete += 1
            print(f"diagnostic game={complete} profile={row['profile']} seed={row['seed']} plies={row['plies']}",
                  flush=True)
    return complete


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("segment", choices=("screen", "diagnostic"))
    args = parser.parse_args()
    plan = config()
    subprocess.run([WORK.parent / "junqi.exe", "has-policy", NATIVE], check=True)
    directory = WORK / args.segment
    directory.mkdir()
    manifest = directory / "inputs.json"
    rt.save(manifest, inputs(args.segment))
    fingerprint = rt.digest(manifest)
    start = perf_counter()
    runner = screen if args.segment == "screen" else diagnostic
    count = runner(directory, plan, start + plan["seconds_per_segment"] - 2, fingerprint)
    log = directory / "runs.jsonl"
    rt.save(directory / "timing.json", dict(count=count, seconds=perf_counter()-start, evidence_sha256=fingerprint,
                                           runs_sha256=rt.digest(log) if log.exists() else None))


if __name__ == "__main__":
    main()

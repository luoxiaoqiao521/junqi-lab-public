"""Verify native controls, CLI integration, and the registered FV evidence."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import run as fv

sys.path[:0] = [str(fv.ROOT / "tests/rt"), str(fv.ROOT / "tests")]
from c2_paired_evidence import labels
from rt2_variant_stats import boot


def check_native():
    output = subprocess.check_output([fv.EXE, fv.RULES], cwd=fv.ROOT, text=True, encoding="utf8")
    return "PASS complete dual/dark mode controls" in output and "PASS tactical depth=3/2" in output


def checked_games(path, plan):
    games = fv.rows(path)
    exe_hash, config_hash = map(fv.digest, (fv.EXE, fv.CONFIG))
    rules = {False: fv.digest(fv.RULES), True: fv.digest(fv.REVEAL)}
    observations = {reveal: fv.observation_fingerprint(reveal) for reveal in rules}
    if len({g["seed"] for g in games}) != len(games) or len({g["layout"] for g in games}) != len(games):
        raise ValueError(f"duplicate seed or layout in {path.name}")
    for game in games:
        if (game["schema"] != "FV0001" or game["exe_sha256"] != exe_hash or game["config_sha256"] != config_hash
                or game["rules_sha256"] != rules[game["reveal"]]
                or game["observation_sha256"] != observations[game["reveal"]]
                or game["prior_sha256"] != plan["prior_sha256"]):
            raise ValueError(f"FV evidence fingerprint mismatch in {path.name}")
    return games


def ladder(plan):
    games = checked_games(fv.WORK / "eg.jsonl", plan)
    archive = {seed: (layout, targets) for seed, _, targets, layout in fv.eg_requests(fv.ARCHIVE, plan)}
    levels = {}
    complete = len(games) == len(archive)
    for game in games:
        layout, targets = archive[game["seed"]]
        observed = [(r["ply"], r["actor"], r["tier"], r["old"], r["before"]) for r in game["roots"]]
        expected = [(r["ply"], r["actor"], r["tier"], r["old"], r["correct"]) for r in targets]
        complete &= game["layout"] == layout and observed == expected
    for tier in (1, 2):
        roots = [root for game in games for root in game["roots"] if root["tier"] == tier]
        transition = Counter(f"{root['before']}->{root['after']}" for root in roots)
        levels[tier] = dict(n=len(roots), before=sum(root["before"] == 1 for root in roots),
                            after=sum(root["after"] == 1 for root in roots), transition=dict(transition))
        complete &= levels[tier]["after"] == levels[tier]["n"] == plan["eg_per_tier"]
    return complete, levels


def effect(plan, probe):
    repeats = plan["continuation_repeats"]
    wanted = fv.points(probe)[:plan["minimum_points"]]
    expected = {(game["seed"], root["ply"]): (game["layout"], root["actor"], root["old"], root["new"])
                for game, root in wanted}
    games = checked_games(fv.WORK / "effect.jsonl", plan)
    used, data = set(), {}
    for name in ("T1", "heuristic-3-all"):
        data[name] = ([], Counter(), Counter())
    for game in games:
        for root in game["roots"]:
            key = (game["seed"], root["ply"])
            claim = (game["layout"], root["actor"], root["old"], root["new"])
            if key in used or expected.get(key) != claim or len(root["pairs"]) != 2*repeats:
                raise ValueError("FV paired evidence does not match registered divergence roots")
            used.add(key)
            for index, pair in enumerate(root["pairs"]):
                old, new = (labels(dict(branch, focal=root["actor"])) for branch in pair)
                name = "T1" if index < repeats else "heuristic-3-all"
                bounds, baseline, treatment = data[name]
                baseline[old[0]] += 1
                treatment[new[0]] += 1
                bounds.append((game["seed"], new[1]-old[2], new[2]-old[1], 1/repeats))
    seeds = sorted({game["seed"] for game, _ in wanted})
    estimates = {}
    decisive = len(used) == len(expected) == plan["minimum_points"]
    for name, (bounds, baseline, treatment) in data.items():
        metrics = boot(bounds, seeds, .05, ratio=True)
        interval = metrics["interval"]
        decisive &= bool(interval and (interval[0] > 0 or interval[1] < 0 or -.02 <= interval[0] <= interval[1] <= .02))
        estimates[name] = dict(metrics, before=dict(baseline), after=dict(treatment))
    return decisive, estimates, len(used)


def cli_game(exe, folder, command, seed, policy):
    path = folder / f"{command}-{seed}-{policy}.jsonl"
    obs = fv.ROOT / "config/observation.json"
    subprocess.run([exe, command, str(seed), path, fv.RULES, obs, policy, fv.PRIOR],
                   cwd=fv.ROOT, check=True, stdout=subprocess.DEVNULL, timeout=300)
    return path, fv.rows(path)[1:]


def cli():
    exe = fv.ROOT / "build/junqi.exe"
    probe = fv.rows(fv.WORK / "probe.jsonl")
    game, root = fv.points(probe)[0]
    commands = ("simulate", "simulate-dual", "simulate-full")
    policy, treatment = "flag-route-belief", "flag-route-belief-proof"
    comparisons, resumed = {}, {}
    branch_status = None
    with TemporaryDirectory(prefix="fv-cli-", dir=fv.WORK) as temp:
        folder = Path(temp)
        for command in commands:
            count = 0
            seeds = (game["seed"],) if command=="simulate-full" else (game["seed"], game["seed"]+1)
            for seed in seeds:
                (baseline_log, old), (proof_log, new) = (
                    cli_game(exe, folder, command, seed, tag) for tag in (policy, treatment))
                if command=="simulate-full":
                    ply = root["ply"]
                    if old[:ply+1] != new[:ply+1] or old[ply+1]["event"][1:3] != root["old"] or (
                            new[ply+1]["event"][1:3] != root["new"]):
                        raise ValueError("FV normal full entry did not activate at the expected root")
                    count += ply+1
                else:
                    if old != new:
                        raise ValueError(f"FV changed on normal {command} entry")
                    count += len(old)-1
                if seed == game["seed"]:
                    ply = min(root["ply"], len(old)-2)
                    status = subprocess.check_output([fv.WORK / "fv_resume.exe", baseline_log, fv.PRIOR, str(ply)],
                                                     cwd=fv.ROOT, timeout=30)
                    resumed[command] = json.loads(status)
                if command=="simulate-full":
                    branch = subprocess.run([exe, "branch", "--log", proof_log, "--ply", str(root["ply"]+1),
                                             "--prior", fv.PRIOR, "--continuations", "0"], cwd=fv.ROOT,
                                            timeout=30, capture_output=True)
                    branch_status = dict(returncode=branch.returncode,
                                         frame_mismatch=b"self-play frame differs" in branch.stderr)
            comparisons[command] = count
    print(json.dumps(dict(status="PASS", exe_sha256=fv.digest(exe), plies=comparisons, resumed=resumed,
                          resume_exe_sha256=fv.digest(fv.WORK / "fv_resume.exe"), branch=branch_status)))


def resumed_modes(report):
    expected = {"simulate": 0, "simulate-dual": 1, "simulate-full": 2}
    resumed = report.get("resumed", {})
    return set(resumed) == set(expected) and all(
        resumed[mode]["visibility"] == code and (resumed[mode]["nodes"] > 0) == (mode == "simulate-full")
        for mode, code in expected.items())


def checked_log(name):
    path = fv.WORK / f"{name}-check.log"
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf8")
    passed = "CHECK PASS" in text and "FV check exit=0" in text
    if name == "full":
        passed &= "golden_seed42_sha256=" in text and "PASS C1 decision audits byte-identical" in text
    return passed


def verify():
    plan = fv.config()
    probe = checked_games(fv.WORK / "probe.jsonl", plan)
    timings = fv.rows(fv.WORK / "timings.jsonl")
    pilot = next((row for row in timings if row["stage"] == "pilot"), None)
    if not pilot:
        raise ValueError("FV pilot evidence is missing")
    measured = fv.probe_summary(probe[:pilot["games"]], pilot["seconds"])
    elapsed = sum(r["seconds"] for r in timings if r["stage"] in {"pilot", "produce"})
    consecutive = [g["seed"] for g in probe] == list(range(plan["first_seed"], plan["first_seed"]+len(probe)))
    cli_report = next(iter(fv.rows(fv.WORK / "cli.log")), {})
    eg_ok, levels = ladder(plan)
    effect_ok, estimates, n = effect(plan, probe)
    controls_ok = check_native() and all(
        (root["old"] == root["new"] or (root["fired"] and not root["exhausted"])) and
        0 <= root["nodes"] <= 250000 for game in probe for root in game["roots"])
    gates = dict(native_controls=controls_ok,
                 cli=cli_report.get("status") == "PASS"
                 and cli_report["exe_sha256"] == fv.digest(fv.ROOT / "build/junqi.exe")
                 and cli_report["resume_exe_sha256"] == fv.digest(fv.WORK / "fv_resume.exe")
                 and set(cli_report["plies"]) == {"simulate", "simulate-dual", "simulate-full"}
                 and resumed_modes(cli_report),
                 eg=eg_ok,
                 pilot=measured["games"]>0 and measured["changed"]>0 and measured["p99_ms"]>0
                 and measured["seconds"] <= plan["pilot_seconds"]+1,
                 fresh_points=n == plan["minimum_points"] and elapsed <= plan["production_seconds"]+1
                 and consecutive and all(not game["reveal"] for game in probe),
                 decisive_effect=effect_ok, fast_check=checked_log("fast"), full_check=checked_log("full"))
    print(json.dumps(dict(gates=gates, eg=levels, pilot=measured, points=n, production_seconds=elapsed,
                          lineups=estimates, sha256={name: fv.digest(fv.WORK / name) for name in
                                                   ("probe.jsonl", "eg.jsonl", "effect.jsonl", "timings.jsonl")
                                                   if (fv.WORK / name).is_file()})))
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    cli()

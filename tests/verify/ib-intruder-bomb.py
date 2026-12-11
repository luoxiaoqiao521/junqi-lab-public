"""Verify IB evidence, production CLI parity and the preregistered gates."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ib"))
from analyze import summarize
from formal_results import summarize as confirm
from run import CONFIG, GUARD, ROOT, WORK, digest, read

BASE = WORK / "base.exe"
CANDIDATE = ROOT / "build/junqi.exe"
OBS = ROOT / "config/observation.json"
REVEAL = ROOT / "config/observation-reveal.json"
DARK_RULES = ROOT / "config/ruleset-selfplay-reveal-cw.json"
PROOF = ROOT / "config/dp-practice.json"


def play(engine, mode, policy, rules, obs, seed, path):
    args = [engine, mode, str(seed), path, rules, obs, policy]
    if policy=="v3-native-proof":
        args.append(PROOF)
    subprocess.run(args, cwd=ROOT, check=True, timeout=240, stdout=subprocess.DEVNULL)
    header, *frames = read(path)
    assert header["policy"] == policy and frames[-1]["result"] in (1, 2, 3, 4)
    return frames


def compare(directory, mode, policy, rules, obs, seed):
    before, after = (directory / f"{mode}-{policy}-{seed}-{leg}.jsonl" for leg in ("base", "candidate"))
    frames = play(BASE, mode, policy, rules, obs, seed, before)
    assert play(CANDIDATE, mode, policy, rules, obs, seed, after)==frames
    assert digest(before)==digest(after)
    return dict(mode=mode, policy=policy, seed=seed, plies=len(frames)-1, sha256=digest(after))


def cli(cfg, games):
    rules = ROOT / cfg["rules"]
    cases = [("simulate-full", "v3-native", rules, OBS, seed) for seed in range(82441001, 82441005)]
    cases += [("simulate", "v3-native", DARK_RULES, REVEAL, seed) for seed in range(82441001, 82441005)]
    cases += [("simulate-full", "v3-native-proof", rules, OBS, 82441005),
              ("simulate", "v3-native-proof", DARK_RULES, REVEAL, 82441005)]
    with TemporaryDirectory(dir=WORK) as tmp, ThreadPoolExecutor(max_workers=4) as pool:
        directory = Path(tmp)
        jobs = [pool.submit(compare, directory, *case) for case in cases]
        game = next(g for g in games if any(r["guard"] and r["old"]!=r["next"] for r in g["roots"]))
        first = next(r for r in game["roots"] if r["guard"] and r["old"]!=r["next"])
        args = (CANDIDATE, "simulate-full", "v3-native", rules)
        off = play(*args, OBS, game["seed"], directory / "smoke-off.jsonl")
        on = play(*args, GUARD, game["seed"], directory / "smoke-on.jsonl")
        move = first["ply"]+1
        assert off[:move]==on[:move]
        assert off[move]["event"][:3]==[first["actor"], *first["old"]]
        assert on[move]["event"][:4]==[first["actor"], *first["next"], 3]
        dark_off = play(CANDIDATE, "simulate", "v3-native", rules, OBS, game["seed"], directory / "dark-off.jsonl")
        dark_on = play(CANDIDATE, "simulate", "v3-native", rules, GUARD, game["seed"], directory / "dark-on.jsonl")
        assert dark_off==dark_on
        return dict(parity=[job.result() for job in jobs], smoke=first,
                    dark_switch_plies=len(dark_on)-1, smoke_seed=game["seed"],
                    base_sha256=digest(BASE), engine_sha256=digest(CANDIDATE))


def main():
    cfg = json.loads(CONFIG.read_bytes())
    games = read(WORK / "roots.jsonl")
    rotations = read(WORK / "whole.jsonl")
    pilot = summarize(games, rotations, read(WORK / "blocks.jsonl"), cfg)
    formal = confirm(games+rotations)
    control = subprocess.check_output([WORK / "controls.exe"], text=True).strip()
    assert control.startswith("PASS IB controls")
    checks = cli(cfg, games)
    checks["smoke"] = {k: checks["smoke"][k] for k in ("ply", "actor", "rank", "old", "next")}
    gates = dict(config=True, controls=True, cli_parity=True, pilot=True, formal_evidence=True,
                 h1=formal["gates"]["h1"], h4=formal["gates"]["h4"])
    print(json.dumps(dict(gates=gates, controls=control, cli=checks, pilot=pilot, formal=formal), sort_keys=True))
    return int(not all(gates.values()))


if __name__ == "__main__":
    sys.exit(main())

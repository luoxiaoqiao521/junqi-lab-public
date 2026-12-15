"""Verify the V5 product entry, frozen outcomes, and EV controls."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/ev"))
from build import ENGINE
from run import digest, measure, read, require
from search_match import engine_command
from statistics_ev import estimate, shared_trajectory

PRODUCT = ROOT / "build/junqi.exe"
CFG = ROOT / "config/ev-confirm-v5.json"
SEARCH = ROOT / "config/v5-search.json"
OBSERVATION = ROOT / "config/observation.json"


def frozen_replay(cfg, directory, lanes):
    archive = ROOT / "build/arena/runs/final-v5-v3.jsonl"
    require(digest(archive) == "83e1985fad01c98bbbd266d79265bda9c0bea28d1c0c845bba49b58880106429",
            "frozen arena reference hash differs")
    cases = [r for r in read(archive) if 1 <= r["deal"] <= 20]
    require(len(cases) == 40, "missing frozen replay games")
    directory.mkdir(parents=True, exist_ok=False)

    # Keep comparing against the frozen 20k prototype after product budget changes.
    historical = directory / "search-20k.json"
    historical.write_text(json.dumps(dict(json.loads(SEARCH.read_bytes()), nodes=20000)), encoding="utf8")

    def one(case):
        seed, team = case["deal"], case["a_team"]
        replay = directory / f"d{seed}-t{team}.jsonl"
        subprocess.run([PRODUCT, "simulate-full", str(seed), replay, ROOT / cfg["rules"], OBSERVATION,
                        "v3-native", f"--v5-team{team}", historical], cwd=ROOT, check=True,
                       stdout=subprocess.DEVNULL, timeout=600)
        header, *frames = read(replay)
        manifest, *trace = read(Path(str(replay) + ".v5.jsonl"))
        require((frames[-1]["result"], frames[-1]["seq"], header["first"], manifest["layouts"]) ==
                (case["result"], case["plies"], case["first"], case["layouts"]),
                f"product differs from prototype at deal {seed} team {team}")
        require(len(trace) == case["plies"] and all(r["ply"] == i for i, r in enumerate(trace)),
                "V5 trace does not cover all decisions")
        require(all(r["nodes"] <= 20000 and r["root_value"] is not None for r in trace if r["actor"] % 2 == team),
                "missing root value or excess product nodes")
        return dict(deal=seed, team=team, result=case["result"], plies=case["plies"], first=case["first"])

    with ThreadPoolExecutor(lanes) as pool, (directory / "aggregate.jsonl").open("x", encoding="utf-8") as log:
        for row in pool.map(one, cases):
            log.write(json.dumps(row) + "\n")
    subprocess.run([PRODUCT, "replay", directory / "d1-t0.jsonl"], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL, timeout=120)
    print("PASS product matches frozen prototype in 40/40 games and the replay loads", flush=True)


def controls(cfg, directory):
    rules = ROOT / cfg["rules"]
    directory.mkdir(parents=True, exist_ok=True)
    for mode in ("simulate", "simulate-dual", "simulate-single"):
        path = directory / f"{mode}.jsonl"
        result = subprocess.run([PRODUCT, mode, "1", path, rules, OBSERVATION, "--v5-team0", SEARCH],
                                cwd=ROOT, capture_output=True, check=False)
        require(result.returncode != 0 and b"requires simulate-full" in result.stderr and not path.exists(),
                f"V5 enabled in {mode}")
    incomplete = directory / "missing-key.json"
    config = json.loads(SEARCH.read_bytes())
    config.pop("threat_centi")
    incomplete.write_text(json.dumps(config), encoding="utf-8")
    result = subprocess.run([PRODUCT, "simulate-full", "1", directory / "missing-output.jsonl",
                            rules, OBSERVATION, "--v5-team0", incomplete], cwd=ROOT, capture_output=True)
    require(result.returncode != 0 and b"missing JSON key: threat_centi" in result.stderr,
            "V5 accepted missing config")
    subprocess.run([ENGINE, rules, "v5-controls", SEARCH], cwd=ROOT, check=True, timeout=120)
    for arm in ("v3-native", "v5-value"):
        rows = []
        for seed in range(53020001, 53020003):
            cmd = engine_command(cfg, {"base": arm, "nodes": 0}, seed, "match")
            cmd[5] = arm
            rows.append(json.loads(subprocess.check_output(cmd, cwd=ROOT, timeout=600)))
        require(all(a["trajectory"] == b["trajectory"] and a["end"] == b["end"] for a, b in
                    (r["games"] for r in rows)), f"{arm} self-match trajectories differ")
        score = estimate(rows, dict(mode="match", subset="all", delta_pp=5), 1.96)
        require(score["estimate_pp"] == 0 and score["ci_pp"] == [0, 0], f"nonzero {arm} self-match")
    require(not shared_trajectory(dict(off_trajectory="1", on_trajectory="2", panel={"changed": 0})),
            "I036 falsely identified games with different trajectories")
    print("PASS configuration rejection, all dark modes, both same-arm controls and I036", flush=True)


def default_parity(cfg, baseline, directory):
    cases = [("simulate", "random"), ("simulate-full", "random"),
             ("simulate", "v3-native-proof"), ("simulate-full", "v3-native")]
    directory.mkdir(parents=True, exist_ok=True)
    for mode, policy in cases:
        old, new = [directory / f"{mode}-{policy}-{leg}.jsonl" for leg in ("old", "new")]
        proof = [ROOT / "config/dp-practice.json"] if policy == "v3-native-proof" else []
        for engine, path in ((baseline, old), (PRODUCT, new)):
            subprocess.run([engine, mode, "42", path, ROOT / cfg["rules"], OBSERVATION, policy, *proof],
                           cwd=ROOT, check=True, stdout=subprocess.DEVNULL, timeout=120)
        require(old.read_bytes() == new.read_bytes(), f"default CLI changed for {mode} {policy}")
        require(not Path(str(new) + ".v5.jsonl").exists(), "default CLI activated V5")
    print(f"PASS default product and practice byte parity {len(cases)}/{len(cases)}", flush=True)


def legacy_ib(reference, lanes):
    cases = []
    for stem in ("ev-confirm-ib-first", "ev-confirm-ib-first-or-near"):
        config = json.loads((ROOT / f"config/{stem}.json").read_bytes())
        for mode in ("whole", "divergence"):
            path = reference / stem / f"{mode}.jsonl"
            with path.open(encoding="utf-8") as log:
                cases.extend((config, mode, json.loads(next(log))) for _ in range(10))

    def one(case):
        config, mode, expected = case
        row = measure(config, mode, expected["seed"], timeout=300)
        if mode == "whole":
            for rotation in row["rotations"]:
                require(shared_trajectory(rotation) == (rotation["panel"]["changed"] == 0), "IB trajectory shares differ")
                del rotation["off_trajectory"], rotation["on_trajectory"]
        expected.pop("provenance")
        require(row == expected, f"IB reference differs at {mode} seed {expected['seed']}")

    with ThreadPoolExecutor(lanes) as pool:
        list(pool.map(one, cases))
    print(f"PASS archived IB outputs {len(cases)}/{len(cases)} rows across both confirmation configurations", flush=True)


def audit_pilot(cfg, path):
    report = json.loads((path / "report.json").read_bytes())
    pins = json.loads((path / "provenance.json").read_bytes())
    require(report["complete"] and report["phase"] == "pilot" and pins["sha256"]["ev.exe"] == digest(ENGINE),
            "incomplete or mismatched V5 pilot")
    settings = cfg["pilot"]
    treatment_budget = json.loads(SEARCH.read_bytes())["nodes"]
    for spec in cfg["comparisons"]:
        rows = read(path / f"{spec['id']}.jsonl")
        require([r["seed"] for r in rows] == list(range(settings["first_seed"], settings["first_seed"] + settings["deals"])),
                "V5 pilot deals are missing or out of order")
        for row in rows:
            require(row["provenance"] == dict(pins, comparison=spec) and len(set(row["layout"])) == 4 and
                    row["first"] in range(4) and [g["team"] for g in row["games"]] == [0, 1], "invalid V5 match pair")
            for game in row["games"]:
                require(len(game["roots"]) == game["end"][1] and game["roots"][0]["actor"] == row["first"], "V5 root coverage differs")
                trajectory = 14695981039346656037
                for ply, root in enumerate(game["roots"]):
                    budget = treatment_budget if root["actor"] % 2 == game["team"] else spec["nodes"]
                    value = root["root_value"]
                    require(root["ply"] == ply and 0 <= root["nodes"] <= budget and
                            (isfinite(value) if root["depth"] else value is None), "invalid V5 decision trace")
                    for point in root["move"]:
                        trajectory = ((trajectory ^ point) * 1099511628211) & (2**64 - 1)
                require(str(trajectory) == game["trajectory"], "V5 trajectory hash differs from recorded moves")
    print("PASS every V5 pilot decision, node limit, trajectory hash and paired seed", flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--parity", type=Path)
    parser.add_argument("--controls", type=Path)
    parser.add_argument("--ib-reference", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--pilot-output", type=Path)
    parser.add_argument("--lanes", type=int, default=10)
    args = parser.parse_args()
    cfg = json.loads(CFG.read_bytes())
    if not (args.parity or args.controls or args.ib_reference or args.baseline or args.pilot_output):
        common_dir = subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                             cwd=ROOT, text=True).strip()
        reference = Path(common_dir).parent / "build"
        with TemporaryDirectory(dir=ROOT / "build") as directory:
            dest = Path(directory)
            controls(cfg, dest / "controls")
            frozen_replay(cfg, dest / "parity", args.lanes)
            legacy_ib(reference / "ev", args.lanes)
            default_parity(cfg, reference / "junqi.exe", dest / "baseline")
        print(json.dumps(dict(gates=dict(product_parity=True, controls=True, ib_reference=True, default_parity=True),
                              engine_sha256=digest(ENGINE))))
        return
    if args.parity:
        frozen_replay(cfg, args.parity, args.lanes)
    if args.controls:
        controls(cfg, args.controls)
    if args.ib_reference:
        legacy_ib(args.ib_reference, args.lanes)
    if args.baseline:
        with TemporaryDirectory(dir=ROOT / "build") as directory:
            default_parity(cfg, args.baseline, Path(directory))
    if args.pilot_output:
        audit_pilot(cfg, args.pilot_output)
    print(json.dumps(dict(gates=dict(product_parity=bool(args.parity), controls=bool(args.controls),
                                     ib_reference=bool(args.ib_reference), default_parity=bool(args.baseline),
                                     pilot=bool(args.pilot_output)), engine_sha256=digest(ENGINE))))


if __name__ == "__main__":
    main()

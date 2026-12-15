"""Compare the product rules with the frozen EV and IB records."""

from concurrent.futures import ThreadPoolExecutor
from itertools import islice
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ev"))
from build import ENGINE, ROOT
from run import digest, measure

WORK = ROOT / "build/ib2"
ARCHIVE = Path("D:/junqi-lab/build")
EV_REFERENCE = ARCHIVE / "ev/ev-confirm-ib-first"
CONFIRM = ROOT / "config/ev-confirm-ib-first.json"
EV_HASHES = {
    "divergence": "c02347b3486285bb0d8917d27a4a9d08c4be9e3f98b364a94c5e9ef25e55e8d4",
    "whole": "86f3f8cef11d73fc85bace042919b9aefa58d92eec8d405d0cd7afcff4fd4eb0",
}
IB_HASH = "d3a2f053b8b533027172e533afa1cd0f932a9be2c4042592f19b6ee4f20441a2"
IB_ENGINE = ROOT / "build/ib/match.exe"
BASELINE = WORK / "baseline.exe"
PRODUCT = ROOT / "build/junqi.exe"
OBS = ROOT / "config/observation.json"
FIRST = ROOT / "config/ib2-first-response.json"
BROAD = ROOT / "config/ib-intruder-bomb.json"
REVEAL = ROOT / "config/observation-reveal.json"
REVEAL_RULES = ROOT / "config/ruleset-selfplay-reveal-cw.json"
PROOF = ROOT / "config/dp-practice.json"


def reference(path, expected_hash, count):
    assert digest(path) == expected_hash, path
    with path.open(encoding="utf-8") as source:
        rows = [json.loads(line) for line in islice(source, count)]
    assert len(rows) == count, path
    return rows


def sync(pool, cfg, mode):
    rows = reference(EV_REFERENCE / f"{mode}.jsonl", EV_HASHES[mode], 400)
    start = cfg["modes"][mode]["first_seed"]

    def check(case):
        seed, frozen = case
        del frozen["provenance"]
        actual = measure(cfg, mode, seed, timeout=180)
        assert actual == frozen, (mode, seed)
        return actual

    records = list(pool.map(check, enumerate(rows, start)))
    if mode == "divergence":
        return dict(layouts=len(records), roots=sum(len(row["roots"]) for row in records))
    return dict(layouts=len(records), rotations=sum(len(row["rotations"]) for row in records))


def broad_records(pool):
    pilot = json.loads((ROOT / "tests/ib/pilot.json").read_bytes())
    rows = reference(ARCHIVE / "ib/whole.jsonl", IB_HASH, 160)

    def check(case):
        seed, frozen = case
        assert (frozen["seed"], frozen["schema"], frozen["stage"]) == (seed, "IB0001", "whole")
        cmd = [IB_ENGINE, ROOT / pilot["rules"], "whole", str(seed), str(pilot["repeats"])]
        actual = json.loads(subprocess.check_output(cmd, cwd=ROOT, timeout=180))
        expected = {key: frozen[key] for key in ("layout", "first", "rotations")}
        assert actual == expected, ("IB whole", seed)
        return len(actual["rotations"])

    rotations = sum(pool.map(check, enumerate(rows, pilot["whole"]["first_seed"])))
    return dict(layouts=len(rows), rotations=rotations)


def play(engine, mode, seed, path, rules, obs, policy="v3-native"):
    command = [engine, mode, str(seed), path, rules, obs, policy]
    if policy == "v3-native-proof":
        command.append(PROOF)
    subprocess.run(command, cwd=ROOT, check=True, timeout=240, stdout=subprocess.DEVNULL)
    header, *frames = [json.loads(line) for line in path.read_bytes().splitlines()]
    assert header["policy"] == policy and frames[-1]["result"] in (1, 2, 3, 4), path
    return frames


def cli_parity(pool, rules):
    cases = [("simulate-full", rules, OBS), ("simulate", REVEAL_RULES, REVEAL)]

    def check(case):
        mode, profile, obs, seed, policy = case
        before, after = [directory / f"{mode}-{seed}-{leg}.jsonl" for leg in ("baseline", "product")]
        a = play(BASELINE, mode, seed, before, profile, obs, policy)
        b = play(PRODUCT, mode, seed, after, profile, obs, policy)
        assert a == b and digest(before) == digest(after), (mode, seed)
        return dict(mode=mode, seed=seed, policy=policy, plies=len(b)-1, sha256=digest(after))

    with TemporaryDirectory(dir=WORK) as tmp:
        directory = Path(tmp)
        games = [(mode, profile, obs, 82441001 + n, "v3-native-proof" if n == 4 else "v3-native")
                 for mode, profile, obs in cases for n in range(5)]
        return list(pool.map(check, games))


def cli_switches(rules):
    row = reference(EV_REFERENCE / "divergence.jsonl", EV_HASHES["divergence"], 10)[-1]
    first = row["roots"][0]
    seed, index = row["seed"], first["ply"] + 1
    with TemporaryDirectory(dir=WORK) as tmp:
        directory = Path(tmp)
        off = play(PRODUCT, "simulate-full", seed, directory / "off.jsonl", rules, OBS)
        on = play(PRODUCT, "simulate-full", seed, directory / "first.jsonl", rules, FIRST)
        assert off[:index] == on[:index] and off[index]["event"][:3] == [first["actor"], *first["old"]]
        assert on[index]["event"][:4] == [first["actor"], *first["next"], 3]
        play(BASELINE, "simulate-full", seed, directory / "old-broad.jsonl", rules, BROAD)
        play(PRODUCT, "simulate-full", seed, directory / "new-broad.jsonl", rules, BROAD)
        assert digest(directory / "old-broad.jsonl") == digest(directory / "new-broad.jsonl")
        dark_off = play(PRODUCT, "simulate", seed, directory / "dark-off.jsonl", rules, OBS)
        dark_first = play(PRODUCT, "simulate", seed, directory / "dark-first.jsonl", rules, FIRST)
        assert dark_off == dark_first
    return dict(seed=seed, ply=first["ply"], old=first["old"], first=first["next"], dark_plies=len(dark_first)-1)


def main():
    start = monotonic()
    cfg = json.loads(CONFIRM.read_bytes())
    rules = ROOT / cfg["rules"]
    subprocess.run([ENGINE, rules, "controls"], cwd=ROOT, check=True, timeout=30)
    with ThreadPoolExecutor(max_workers=max(1, (os.cpu_count() or 1) - 1)) as pool:
        sync_counts = {mode: sync(pool, cfg, mode) for mode in ("divergence", "whole")}
        unchanged_broad = broad_records(pool)
        unchanged_default = cli_parity(pool, rules)
    switches = cli_switches(rules)
    hashes = {path.name: digest(path) for path in (CONFIRM, BASELINE, PRODUCT, ENGINE, IB_ENGINE)}
    print(json.dumps(dict(
        gates=dict(controls=True, sync=True, broad=True, default=True, switches=True),
        sync=sync_counts, unchanged_broad=unchanged_broad, unchanged_default=unchanged_default,
        switches=switches, sha256=hashes, seconds=round(monotonic()-start, 3)), sort_keys=True))


if __name__ == "__main__":
    main()

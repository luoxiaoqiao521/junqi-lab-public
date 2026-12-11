"""Run RT2's continuation pilot and doubled-attempt prefix diagnostic."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

import clockwise_probe as probe
from rt2_design import read

rt = probe.rt
WORK = probe.WORK / "followup"
REPEATS = 4
SYNC_V3 = """
import runpy, sys
game = runpy.run_path(sys.argv[1])
player = game['GrandmasterV3']
choose = player.choose
def checked(self, turn, use_clock=True):
    move = choose(self, turn, use_clock)
    if self.sync_broken or self.cursor != turn['ply'] or self.turn_order != (0, 3, 2, 1):
        raise SystemExit('frozen v3 lost prefix synchronization')
    return move
player.choose = checked
game['run'](sys.stdin, sys.stdout, use_clock=False)
"""


def configure():
    probe.configure()
    if probe.inputs() != read(probe.WORK / "probe-inputs.json"):
        raise ValueError("original probe provenance differs")
    WORK.mkdir(parents=True, exist_ok=True)
    rt.EXE, rt.WORK = WORK / "continuation.exe", WORK
    paths = (rt.EXE, Path(__file__), probe.ROOT / "tests/rt/continuation.cpp")
    return dict(source={path.name: rt.digest(path) for path in paths},
                original=rt.digest(probe.WORK / "probe-inputs.json"),
                v3=rt.V3, prior=rt.PRIOR_HASH, repeats=REPEATS)


class Followup(rt.MatchRun):
    def __init__(self, seed, focal, mode):
        super().__init__(probe.PROFILE, seed, focal, rt.TEACHER, "v3", rt.CONFIG)
        self.command.append(str(mode))

    def start_players(self, stack: ExitStack, init):
        players = {}
        for seat, packet in enumerate(rt.seat_init_packets(init, (1, 1, 1, 1), 1000)):
            if seat == self.identity["focal"]:
                continue
            player = rt.Peer([sys.executable, "-I", "-B", "-c", SYNC_V3, str(rt.PLAYER)], WORK)
            stack.callback(player.close)
            player.exchange(packet, timeout=rt.RECEIVE, reply=False)
            players[seat] = player
        return players


def indexed(path, fields, fingerprint):
    rows = {}
    if path.is_file():
        for line in path.read_bytes().splitlines():
            row = json.loads(line)
            key = tuple(row[field] for field in fields)
            if row["evidence_sha256"] != fingerprint or key in rows:
                raise ValueError("duplicate or mismatched continuation evidence")
            rows[key] = row
    return rows


def run_queue(path, fields, keys, action, fingerprint):
    rows = indexed(path, fields, fingerprint)
    if not rows.keys() <= set(keys):
        raise ValueError("unexpected continuation evidence key")
    with ThreadPoolExecutor(max_workers=rt.LANES) as pool:
        jobs = {pool.submit(action, *key): key for key in keys if key not in rows}
        for job in as_completed(jobs):
            key = jobs[job]
            row = job.result()
            row["evidence_sha256"] = fingerprint
            rt.append_jsonl(path, row)
            rows[key] = row
            print(json.dumps(dict(mode=path.stem, key=key, seconds=row["seconds"])), flush=True)
    return rows


def prefix_leg(seed, focal, mode, baseline):
    match = Followup(seed, focal, mode)
    row = match.run()
    row["events_sha256"] = sha256(json.dumps(match.events, separators=(",", ":")).encode()).hexdigest()
    fields = ("events_sha256", "opening", "first", "result", "plies")
    if any(row[key] != baseline[seed, focal][key] for key in fields):
        raise ValueError(f"{mode} replay diverged from the frozen T1/v3 trajectory")
    if mode == "shadow":
        row["events"] = match.events
    return row


def prefix_jobs(mode, fingerprint):
    original = rt.records(probe.WORK / "probe-prefix.jsonl")
    reference = {(seed, seat): row for (seed, seat, _), row in original.items()}
    fields = ("seed", "focal")
    path = WORK / f"{mode}.jsonl"
    rows = run_queue(path, fields, sorted(reference), lambda s, f: prefix_leg(s, f, mode, reference), fingerprint)
    for key, row in rows.items():
        original_roots = reference[key]["rt"]
        earlier = [root for root in row["rt"] if root["ply"] < 80]
        if [(r["ply"], r["actor"], r["old"]) for r in earlier] != [
            (r["ply"], r["actor"], r["old"]) for r in original_roots
        ]:
            raise ValueError("paired probe roots differ")
        if mode == "shadow" and any(
            {k: v for k, v in new.items() if k != "ns"} != {k: v for k, v in old.items() if k != "ns"}
            for old, new in zip(original_roots, earlier, strict=True)
        ):
            raise ValueError("frozen RT root trace did not reproduce")
    return rows


def changed(shadow):
    return {(seed, focal, root["ply"]): root for (seed, focal), row in shadow.items()
            for root in row["rt"] if root["old"] != root["new"]}


def branch_leg(seed, focal, ply, repeat, arm, shadow, divergences):
    root = divergences[seed, focal, ply]
    row = shadow[seed, focal]
    prefix = row["events"][:ply]
    path = WORK / "branches" / f"{seed}-{focal}-{ply}-{repeat}-{arm}.json"
    expected = root[arm]
    rt.save(path, dict(prefix=[event[2:4] for event in prefix], forced=expected, repeat=repeat))
    match = Followup(seed, focal, path)
    result = match.run()
    if (match.events[:ply] != prefix or match.events[ply][1:4] != [focal, *expected] or
            (result["opening"], result["first"]) != (row["opening"], row["first"])):
        raise ValueError("continuation replay, root move or opening differs")
    event_hash = sha256(json.dumps(match.events[ply:], separators=(",", ":")).encode()).hexdigest()
    return dict(result, ply=ply, repeat=repeat, arm=arm, continuation_sha256=event_hash)


def branch_jobs(fingerprint):
    shadow = indexed(WORK / "shadow.jsonl", ("seed", "focal"), fingerprint)
    divergences = changed(shadow)
    if len(shadow) != 24 or not divergences:
        raise ValueError("full shadow trajectories or divergence roots missing")
    (WORK / "branches").mkdir(exist_ok=True)
    keys = [(*root, repeat, arm) for root in sorted(divergences) for repeat in range(REPEATS)
            for arm in ("old", "new")]
    action = lambda *key: branch_leg(*key, shadow, divergences)
    return run_queue(WORK / "branch.jsonl", ("seed", "focal", "ply", "repeat", "arm"), keys, action, fingerprint)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("double", "shadow", "branch"))
    args = parser.parse_args()
    start = perf_counter()
    manifest = WORK / "inputs.json"
    inputs = configure()
    if not manifest.is_file():
        rt.save(manifest, inputs)
    elif read(manifest) != inputs:
        raise ValueError("follow-up inputs changed during resume")
    fingerprint = rt.digest(manifest)
    rows = (branch_jobs(fingerprint) if args.mode == "branch" else prefix_jobs(args.mode, fingerprint))
    summary = dict(mode=args.mode, seconds=perf_counter() - start, count=len(rows), evidence_sha256=fingerprint,
                   outcomes=dict(Counter(row["result"] for row in rows.values())))
    rt.save(WORK / f"{args.mode}-run.json", summary)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()

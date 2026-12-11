"""Compare independent full games and teacher-forced moves from frozen v3."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from probe import FROZEN, PROFILES, ROOT, SOURCE, game, sha256


FIRST_SEED = 7805663801134102000
ENGINE = ROOT / "build/junqi.exe"
NATIVE = ROOT / "build/v3n_protocol.exe"
EVIDENCE = ROOT / "build/v3n"


def simulated_events(engine, profile, seed, folder):
    rules, obs = (ROOT / "config" / name for name in PROFILES[profile])
    log = folder / "native.jsonl"
    start = perf_counter()
    subprocess.run([engine, "simulate", str(seed), log, rules, obs, "v3-native"], check=True,
                   capture_output=True, timeout=180)
    elapsed = perf_counter() - start
    with log.open(encoding="utf-8") as stream:
        header = json.loads(next(stream))
        if header.get("policy") != "v3-native":
            raise ValueError("wrong native rollout policy")
        events = []
        for frame in map(json.loads, stream):
            if "decision" in frame:
                raise ValueError("private native policy emitted a scoring breakdown")
            if frame["event"] is None:
                continue
            actor, origin, destination, outcome, retired, reveal = frame["event"]
            events.append([frame["seq"], actor, origin, destination, outcome, reveal, retired,
                           frame["auto_skipped_mask"]])
    return events, elapsed


def compare(engine, native, profile, index):
    episode = 1 + list(PROFILES).index(profile) * 100 + index
    seed = FIRST_SEED + episode - 1
    with TemporaryDirectory(prefix=f"{profile}-{index:03d}-", dir=EVIDENCE) as scratch:
        folder = Path(scratch)
        row, reference, latency, mismatches = game(engine, folder, profile, seed, episode, native)
        observed, seconds = simulated_events(engine, profile, seed, folder)
    first = next((i for i, (a, b) in enumerate(zip_longest(reference, observed)) if a != b), None)
    return dict(row, forced_decisions=len(latency), forced_mismatches=mismatches,
                independent_matched=len(reference) if first is None else first,
                independent_first_difference=first, independent_native_decisions=len(observed),
                native_seconds=seconds, native_decision_seconds=latency,
                reference_events_sha256=sha256(json.dumps(reference).encode()).hexdigest(),
                native_events_sha256=sha256(json.dumps(observed).encode()).hexdigest())


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if not 0 <= args.first < args.end <= 100 or not 1 <= args.jobs <= 8:
        parser.error("invalid game block or job count")
    reference_hash = sha256(SOURCE.read_bytes()).hexdigest()
    if reference_hash != FROZEN:
        raise ValueError("unexpected yardstick SHA-256")
    engine_hash = sha256(ENGINE.read_bytes()).hexdigest()
    native_hash = sha256(NATIVE.read_bytes()).hexdigest()
    specs = [(profile, i) for i in range(args.first, args.end) for profile in PROFILES]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = pool.map(lambda spec: compare(ENGINE, NATIVE, *spec), specs)
        passed = True
        total = 0
        for row in results:
            total += row["forced_decisions"]
            passed &= (row["independent_first_difference"] is None and not row["forced_mismatches"] and
                       row["result"]["kind"] != "technical" and all(row["decisions"]) and
                       row["forced_decisions"] == sum(row["decisions"]))
            print(json.dumps(dict(row, engine_sha256=engine_hash, native_sha256=native_hash,
                                  reference_sha256=reference_hash)), flush=True)
    print(json.dumps(dict(passed=passed, games=len(specs), decisions=total)), flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Regenerate the 632 frozen T1 belief legs for offline step diagnostics."""

from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import gzip
import json
from time import perf_counter

from c2_paired_evidence import ROOT, V3, digest, play
from p0_3c_certified_paired import PLAYER, PRIOR, PRIOR_HASH, PROFILES
from t1_live_panel import SETTLEMENT, TRACE_KEYS, freeze, save_trace, setup


WORK = ROOT / "build/chain-h-t1-regenerated"
PANEL = ROOT / "docs/review_inputs/t1-live-panel.jsonl"
PANEL_SHA = "2af6200b70e0f2e4ce65c35a10d763b23ee0d783241b91afeeda985c2bea49b3"
POLICY = "flag-route-belief"


def freeze_inputs():
    locked, _ = setup()
    if digest(PANEL) != PANEL_SHA or digest(PLAYER) != V3 or digest(PRIOR) != PRIOR_HASH:
        raise ValueError("T1 panel, player or prior seal differs")
    rows = [row for row in map(json.loads, PANEL.read_bytes().splitlines()) if row["policy"] == POLICY]
    expected = {(row["profile"], row["seed"], row["focal"]): row for row in rows}
    keys = list(product(PROFILES, locked["seeds"], range(4)))
    if len(keys) != 632 or expected.keys() != set(keys) or len(expected) != len(rows):
        raise ValueError("T1 belief arm ownership does not match the iteration panel")
    return freeze(locked), keys, expected


def check_row(row, expected):
    for key in (*SETTLEMENT, "profile", "seed", "focal", "policy", "arm"):
        if row[key] != expected[key]:
            raise ValueError(f"frozen settlement differs at {key}")
    seats = [0] * 4
    for index, event in enumerate(row["events"], 1):
        if len(event) != 8 or event[0] != index or event[1] not in range(4):
            raise ValueError("invalid regenerated event shape")
        seats[event[1]] += 1
    if sum(seats) != row["plies"] or seats != row["decisions"]:
        raise ValueError("trace does not account for every decision")


def trace_path(profile, seed, focal):
    return WORK / "traces" / f"{profile}-{seed}-{focal}-belief.jsonl.gz"


def load_trace(path):
    row = json.loads(gzip.decompress(path.read_bytes()))
    if row.get("version") != 1 or set(row) != {*TRACE_KEYS, "version"}:
        raise ValueError("unexpected trace schema")
    return row


def regenerate(max_legs):
    exe, keys, expected = freeze_inputs()
    started = perf_counter()
    work_digest = sha256()
    total_bytes = played = 0
    WORK.mkdir(parents=True, exist_ok=True)
    chosen = keys[:max_legs]
    for index, (profile, seed, focal) in enumerate(chosen, 1):
        path = trace_path(profile, seed, focal)
        try:
            reference = expected[profile, seed, focal]
            if path.exists():
                check_row(load_trace(path), reference)
            else:
                row = play(exe, ROOT / "config" / PROFILES[profile], seed, focal, POLICY, WORK,
                           PRIOR, live_audit=True, keep_events=True)
                row.update(profile=profile, arm="belief")
                check_row(row, reference)
                save_trace(path, row)
                played += 1
        except Exception as error:
            raise SystemExit(f"T1 regeneration stopped at {profile}/{seed}/{focal}: {error}") from None
        raw = path.read_bytes()
        total_bytes += len(raw)
        work_digest.update(sha256(raw).digest())
        if index % 16 == 0 or index == len(chosen):
            print(f"T1 trajectories verified {index}/{len(chosen)}, replayed {played}", flush=True)
    result = dict(verified=len(chosen), replayed=played, bytes=total_bytes, trace_sha256=work_digest.hexdigest(),
                  new_evaluation_games=0, seconds=perf_counter()-started, referee_sha256=digest(exe))
    if len(chosen) == len(keys):
        summary = WORK / "aggregate.json"
        pending = summary.with_suffix(".tmp")
        pending.write_text(json.dumps(result, sort_keys=True)+"\n", encoding="ascii")
        pending.replace(summary)
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--max-legs", type=int, default=632)
    args = parser.parse_args()
    if not 1 <= args.max_legs <= 632:
        parser.error("max-legs must be 1..632")
    regenerate(args.max_legs)

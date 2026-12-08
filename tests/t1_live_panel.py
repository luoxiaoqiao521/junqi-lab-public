"""Run or resume the frozen T1 paired iteration panel."""

from argparse import ArgumentParser
from collections import Counter
import gzip
from itertools import product
import json
from math import ceil
from statistics import mean
from time import perf_counter

from c2_paired_evidence import build, labels, paired_interval, play, save
from p0_3c_certified_paired import PLAYER, PRIOR, ROOT, PROFILES, digest, score_bounds
from state import PANEL_SEEDS

WORK = ROOT / "build/t1-live-belief/panel"
ARMS = {"certified": "flag-route-certified", "belief": "flag-route-belief"}
T0 = ROOT / "docs/review_inputs/t0-calibration.jsonl"
T0_HASH = "796c319f3953cd9260a28c49cb5ad8c8af40499808d7871fd1f695be235b743c"
SETTLEMENT = ("opening", "first", "plies", "result", "end_reason", "decisions")
TRACE_KEYS = (*SETTLEMENT, "profile", "seed", "focal", "policy", "arm", "events")


def setup():
    prior_plan = json.loads(T0.with_name("t0-calibration-summary.json").read_bytes())["plan"]
    seed_path, seed_hash = PANEL_SEEDS["iteration_panel_seeds_sha256"]
    seed_file = ROOT / seed_path
    seeds = json.loads(seed_file.read_bytes())
    if len(seeds) != 79 or len(set(seeds)) != 79 or digest(seed_file) != seed_hash or digest(T0) != T0_HASH:
        raise ValueError("T0 iteration inputs do not match their frozen hashes")
    locked = dict(seeds=seeds, rules={p: digest(ROOT / "config" / f) for p, f in PROFILES.items()},
                  player=digest(PLAYER), prior=digest(PRIOR), cap=400)
    if any(value != prior_plan[key] for key, value in locked.items()):
        raise ValueError("T1 paired inputs differ from the sealed T0 plan")
    locked.update(arms=ARMS, historical=T0_HASH)
    baseline = {(row["profile"], row["seed"], row["focal"]): row for row in
                map(json.loads, T0.read_bytes().splitlines()) if row["arm"] == "C"}
    if baseline.keys() != set(product(PROFILES, locked["seeds"], range(4))):
        raise ValueError("incomplete T0 certified comparison")
    return locked, baseline


def freeze(locked):
    WORK.mkdir(parents=True, exist_ok=True)
    manifest = WORK / "plan.json"
    executable = WORK / "c2_evidence_match.exe"
    if not manifest.exists():
        executable = build(WORK)
        save(manifest, dict(locked, binary=digest(executable)))
    if json.loads(manifest.read_bytes()) != dict(locked, binary=digest(executable)):
        raise ValueError("T1 resume inputs or referee binary changed")
    return executable


def validate(row, profile, seed, seat, arm, reference, *, arms=ARMS, reference_arm="certified"):
    expected = profile, seed, seat, arm, arms[arm]
    if tuple(row[k] for k in ("profile", "seed", "focal", "arm", "policy")) != expected:
        raise ValueError("T1 leg does not match its plan")
    audit = row["live_audit"]
    if not 1 <= row["plies"] <= 400 or sum(row["decisions"]) != row["plies"] or row["type"] != "end":
        raise ValueError("invalid T1 ending or move count")
    if audit["violations"] != 0 or audit["decisions"] != row["plies"] or audit["rank_checks"] < row["plies"]:
        raise ValueError("rank-mask assertion did not cover all decisions")
    if len(audit["ns"]) != row["decisions"][seat] or any(not 0 < select <= tracked for select, tracked in audit["ns"]):
        raise ValueError("incomplete T1 focal timings")
    fields = SETTLEMENT if arm == reference_arm else SETTLEMENT[:2]
    if any(row[k] != reference[k] for k in fields):
        raise ValueError("T1 opening or certified settlement differs from frozen T0 leg")


def save_trace(path, row):
    events = row["events"]
    if len(events) != row["plies"] or any(len(event) != 8 or event[0] != index
                                         for index, event in enumerate(events, 1)):
        raise ValueError("T1 trace sequence mismatch")
    data = {key: row[key] for key in TRACE_KEYS}
    data["version"] = 1
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(encoded, compresslevel=6, mtime=0))
    temporary.replace(path)


def block(profile, seed, executable, baseline):
    rules = ROOT / "config" / PROFILES[profile]
    rows = []
    for seat in range(4):
        order = tuple(ARMS) if (seed + seat) % 2 == 0 else tuple(reversed(ARMS))
        for arm in order:
            path = WORK / f"{profile}-{seed}-{seat}-{arm}.json"
            fault = path.with_suffix(".fault.json")
            if fault.exists():
                raise RuntimeError(f"recorded fault at {profile}/{seed}/{seat}/{arm}: {fault.read_text(encoding='utf-8')}")
            try:
                if path.exists():
                    row = json.loads(path.read_bytes())
                else:
                    row = play(executable, rules, seed, seat, ARMS[arm], WORK, PRIOR, live_audit=True,
                               keep_events=True)
                    row.update(profile=profile, arm=arm)
                validate(row, profile, seed, seat, arm, baseline[profile, seed, seat])
                if "events" in row:
                    save_trace(WORK / "traces" / f"{path.stem}.jsonl.gz", row)
                    del row["events"]
            except Exception as error:
                save(fault, dict(reason=str(error)))
                raise RuntimeError(f"{profile}/{seed}/{seat}/{arm}: {error}") from error
            if not path.exists():
                save(path, row)
            rows.append(row)
    return rows


def timing(rows):
    timings = sorted(rows)
    if not timings:
        return None
    return {key: timings[ceil(len(timings)*q)-1]/1e6 for key, q in (("p50_ms", .5), ("p95_ms", .95))}


def analyze(blocks, arms=ARMS):
    counts, edges = {}, []
    for group in blocks:
        lo, hi = (score_bounds([row for row in group if row["arm"] == arm]) for arm in arms)
        edges.append((hi[0]-lo[1], hi[1]-lo[0]))
    for arm in arms:
        legs = [row for group in blocks for row in group if row["arm"] == arm]
        clock = [sample for row in legs for sample in row["live_audit"]["ns"]]
        counts[arm] = dict(games=len(legs), counts=Counter(labels(row)[0] for row in legs),
                           bounds=score_bounds(legs) if legs else None,
                           decisions=sum(row["live_audit"]["decisions"] for row in legs),
                           rank_checks=sum(row["live_audit"]["rank_checks"] for row in legs),
                           focal_timed=len(clock), select=timing(sample[0] for sample in clock),
                           tracked_turn=timing(sample[1] for sample in clock))
    interval = None
    if len(edges) > 1:
        lows, highs = zip(*edges, strict=True)
        interval = [paired_interval(lows)[0], paired_interval(highs)[1]]
    return dict(blocks=len(blocks), arms=counts, block_bounds=edges, interval=interval,
                bounds=[mean(edge[i] for edge in edges) for i in (0, 1)] if edges else None)


def discard_incomplete(profile, seed, work=WORK):
    legs = list(work.glob(f"{profile}-{seed}-[0-3]-*.json"))
    legs = [path for path in legs if not path.name.endswith(".fault.json")]
    if not 0 < len(legs) < 8:
        return
    folder = work / "incomplete" / f"{profile}-{seed}"
    folder.mkdir(parents=True, exist_ok=True)
    for path in legs:
        dest = folder / path.name
        suffix = 1
        while dest.exists():
            dest = folder / f"{path.stem}.{suffix}.json"
            suffix += 1
        path.rename(dest)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=float, default=85)
    args = parser.parse_args()
    settings, baseline = setup()
    executable = freeze(settings)
    panels = {profile: [] for profile in PROFILES}
    seeds = settings["seeds"]
    start = perf_counter()
    try:
        for profile in PROFILES:
            for i, seed in enumerate(seeds, 1):
                if perf_counter()-start >= args.minutes*60:
                    return
                discard_incomplete(profile, seed)
                panels[profile].append(block(profile, seed, executable, baseline))
                print(f"T1 {profile} {i}/{len(seeds)} blocks", flush=True)
    finally:
        groups = {profile: analyze(blocks) for profile, blocks in panels.items()}
        rows = [row for blocks in panels.values() for group in blocks for row in group]
        save(WORK / "result.json", dict(profiles=groups, seconds=perf_counter()-start,
                                        leg_seconds=sum(row["seconds"] for row in rows)))
        data = (json.dumps({k: v for k, v in row.items() if k != "seconds" and k != "live_audit"}
                           | {"live_audit": {k: v for k, v in row["live_audit"].items() if k != "ns"}},
                           sort_keys=True, separators=(",", ":")) for row in rows)
        archive = WORK / "games.jsonl"
        temporary = archive.with_suffix(".tmp")
        temporary.write_bytes("".join(line+"\n" for line in data).encode())
        temporary.replace(archive)


if __name__ == "__main__":
    main()

"""Measure RT on untouched clockwise T1/v3 prefixes and on paired full games."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

import paired as rt
from t0_power import minimum_blocks, power
from t0_seed_inventory import Inventory, STARTS, contents, inventory_refs, public_objects

ROOT = rt.ROOT
WORK = ROOT / "build/rt2"
PROFILE = "dark-cw"
RULES = "ruleset-selfplay-cw.json"
PROBE_SEEDS = tuple(range(1992000000, 1992000006))
FROZEN_RT = "9ae598e3d6f648950211e9edc78b820845254ccc750a03abf08d17a0f5869ee5"
MAIN_SEED_START = 1994000000


def preflight():
    path = ROOT / "tests/verify/cw-clockwise-profile.py"
    spec = importlib.util.spec_from_file_location("cw_verify", path)
    cw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cw)
    cw.MIRROR = WORK / "cw_mirror.exe"
    rt.build("tests/cw/mirror.cpp", cw.MIRROR)
    rules = cw.check_profiles()["ruleset-selfplay"]
    prior = cw.check_prior()
    # CW's archived direction inventory establishes that C3 uses native local
    # slots from clockwise sources, while the alternate orientation reflects them.
    if (prior["sha256"] != rt.PRIOR_HASH or prior["swapped_pairs"] != 10 or
            prior["asymmetric_slots"] != 20 or prior["empirical_tv_max"] != .103977):
        raise ValueError("C3 clockwise prior does not reproduce the CW orientation diagnostic")
    return dict(prior=prior, rules=rules, native_mirror_sha256=rt.digest(cw.MIRROR))


def check_seed_reserve():
    windows = {"probe": (PROBE_SEEDS[0], PROBE_SEEDS[-1]), "panel": (MAIN_SEED_START, MAIN_SEED_START + 319)}
    # Use T0's published reservation coordinates, with its full guard on either
    # side. Keep the sealed promotion files out of the historical content scan.
    for low, high in windows.values():
        if any(low <= start + 1_000_000 and high >= start - 1_000_000 for start in STARTS.values()):
            raise ValueError("RT2 seed reserve intersects T0's panel reservation")
    refs = inventory_refs()
    objects = [(oid, path) for oid, path in public_objects(refs)
               if "promotion-panel" not in path.casefold() and "promotion_panel" not in path.casefold()]
    index = Inventory(windows)
    for path, body in contents(objects):
        for number, line in enumerate(body.splitlines(), 1):
            index.add_line(line, f"{path}:{number}")
    if any(low <= value <= high for low, high in windows.values() for value in index.near):
        raise ValueError("RT2 seed reserve intersects a historical literal")
    for low, high in windows.values():
        if any(a <= high and low <= b for a, b in index.spans):
            raise ValueError("RT2 seed reserve intersects a historical interval")
    return dict(refs=refs, windows=windows, inspected_blobs=len(objects))


def configure():
    WORK.mkdir(parents=True, exist_ok=True)
    rt.WORK = WORK
    rt.EXE = WORK / "rt_rollout_teacher.exe"
    rt.PROFILES = dict(rt.PROFILES, **{PROFILE: RULES})
    rt.verify_assets()
    if rt.digest(rt.CONFIG) != FROZEN_RT:
        raise ValueError("RT operator config differs from phase one")


def inputs():
    paths = (Path(__file__), Path(rt.__file__), ROOT / "tests/rt/match.cpp",
             rt.EXE, ROOT / "config" / RULES, rt.CONFIG)
    return dict(v3=rt.V3, prior=rt.PRIOR_HASH,
                files={p.relative_to(ROOT).as_posix(): rt.digest(p) for p in paths})


def run_leg(seed, focal, arm, companions, fingerprint):
    match = rt.MatchRun(PROFILE, seed, focal, arm, companions, rt.CONFIG if arm == rt.TEACHER else None)
    row = match.run()
    row["events_sha256"] = sha256(json.dumps(match.events, separators=(",", ":")).encode()).hexdigest()
    row["evidence_sha256"] = fingerprint
    return row


def prefix(rows, fingerprint):
    path = WORK / "probe-prefix.jsonl"
    existing = rt.records(path)
    if any(key not in rows or key[2] != rt.TEACHER or row["evidence_sha256"] != fingerprint
           or row["profile"] != PROFILE or row["companions"] != "v3-prefix" for key, row in existing.items()):
        raise ValueError("prefix provenance mismatch")
    with ThreadPoolExecutor(max_workers=rt.LANES) as pool:
        jobs = [pool.submit(run_leg, seed, seat, rt.TEACHER, "v3-prefix", fingerprint)
                for seed in PROBE_SEEDS for seat in range(4) if (seed, seat, rt.TEACHER) not in existing]
        for job in as_completed(jobs):
            row = job.result()
            rt.append_jsonl(path, row)
            existing[row["seed"], row["focal"], row["policy"]] = row
    roots = []
    for (seed, seat, _), row in existing.items():
        baseline = rows[seed, seat, rt.STUDENT]
        if any(row[k] != baseline[k] for k in ("opening", "first", "result", "events_sha256")):
            raise ValueError("shadow RT changed the baseline prefix trajectory")
        roots.extend(row["rt"])
    return roots


def paired(fingerprint):
    path = WORK / "probe-games.jsonl"
    rows = rt.records(path)
    rt.validated_blocks(rows, PROBE_SEEDS, "v3", PROFILE, fingerprint)
    with ThreadPoolExecutor(max_workers=rt.LANES) as pool:
        jobs = [pool.submit(run_leg, *key, "v3", fingerprint) for key in rt.games(PROBE_SEEDS) if key not in rows]
        for job in as_completed(jobs):
            row = job.result()
            rt.append_jsonl(path, row)
            rows[row["seed"], row["focal"], row["policy"]] = row
            print(json.dumps(dict(seed=row["seed"], seat=row["focal"], arm=row["policy"],
                                  seconds=row["seconds"])), flush=True)
    return rows


def plan(blocks, shadow_roots):
    worlds = json.loads(rt.CONFIG.read_bytes())["worlds"]
    score = rt.panel_summary(blocks, worlds)
    sd = max(score["block_variance"]) ** .5
    delta = .04
    required = minimum_blocks(sd, effect=delta) if sd else 2
    n = min(320, required + required % 2)
    per_arm = {arm: mean(row["seconds"] for block in blocks for row in block if row["policy"] == arm)
               for arm in (rt.STUDENT, rt.TEACHER)}
    r = rt.probe_summary(shadow_roots, worlds)
    return dict(delta=delta, alpha=.05, target_power=.8, block_sd=sd, required_blocks=required, blocks=n,
                planned_power=power(n, delta * n ** .5 / sd) if sd else 1.0, interim_blocks=n // 2,
                seconds_per_game=per_arm, main_lock_hours=4 * n * sum(per_arm.values()) / (3600 * rt.LANES),
                probe_seeds=PROBE_SEEDS, prefix=r, paired=score)


def main():
    configure()
    start = perf_counter()
    manifest = WORK / "probe-inputs.json"
    if not manifest.is_file():
        rt.save(WORK / "orientation.json", preflight())
        rt.save(WORK / "seed-reserve.json", check_seed_reserve())
        rt.build("tests/rt/match.cpp", rt.EXE)
        rt.save(manifest, inputs())
    elif json.loads(manifest.read_bytes()) != inputs():
        raise ValueError("probe inputs changed during resume")
    fingerprint = rt.digest(manifest)
    rows = paired(fingerprint)
    blocks = rt.validated_blocks(rows, PROBE_SEEDS, "v3", PROFILE, fingerprint)
    roots = prefix(rows, fingerprint)
    if len(blocks) != len(PROBE_SEEDS) or not roots:
        raise ValueError("incomplete probe")
    report = plan(blocks, roots)
    report.update(input_sha256=fingerprint, seconds=perf_counter() - start)
    rt.save(WORK / "probe-summary.json", report)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    sys.exit(main())

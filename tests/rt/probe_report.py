"""Recompute stage-one CPU-lock cost from the six-lane off-panel probe."""

import json
from statistics import mean

from paired import (
    ATTEMPT_LIMITS, EXE, LANES, PRIOR_HASH, PROBE_SEEDS, PROFILES, ROOT, V3, WORK, digest, probe_config, probe_summary,
)


def read(path):
    return json.loads(path.read_bytes())


def validated_roots(base, trial):
    fields = ("profile", "seed", "first", "opening", "result", "end_reason", "plies", "decisions")
    if any(base[key] != trial[key] for key in fields):
        raise RuntimeError("RT probe did not preserve the T1 game")
    if [root["ply"] for root in trial["rt"]] != list(range(trial["focal"], trial["plies"], 20)):
        raise RuntimeError("incomplete RT root schedule")
    return trial["rt"]


def baselines():
    t1, v3 = {}, {}
    for seed in PROBE_SEEDS:
        native = WORK / f"probe-dark-{seed}-0.json"
        paths = [WORK / f"probe-v3-dark-{seed}-{seat}.json" for seat in range(4)]
        if not native.exists() or not all(path.exists() for path in paths):
            continue
        t1[seed] = game = read(native)
        rotation = [read(path) for path in paths]
        for seat, row in enumerate(rotation):
            if (row["opening"], row["first"], row["seed"], row["focal"]) != (
                game["opening"], game["first"], seed, seat
            ):
                raise RuntimeError("RT off-panel v3 pairing changed")
        v3[seed] = dict(turns=sum(row["decisions"][row["focal"]] for row in rotation),
                        seconds=sum(row["seconds"] for row in rotation))
    return t1, v3


def estimate():
    t1, v3 = baselines()
    measurements = {}
    for attempts in ATTEMPT_LIMITS:
        path = WORK / f"probe-{attempts}.json"
        row = measurements[attempts] = dict(config_sha256=digest(path) if path.is_file() else None, gates=None)
        if not path.is_file() or len(t1) != len(PROBE_SEEDS):
            continue
        config = read(path)
        if config != probe_config(attempts):
            raise RuntimeError("RT probe config changed")
        trials = [WORK / f"probe-dark-{seed}-{attempts}.json" for seed in PROBE_SEEDS]
        if not all(path.exists() for path in trials):
            continue
        roots = [root for seed, path in zip(PROBE_SEEDS, trials, strict=True)
                 for root in validated_roots(t1[seed], read(path))]
        report = probe_summary(roots, config["worlds"])
        # Decision and v3 durations were measured while sharing the six game lanes.
        turn_time = mean(r["turns"] for r in v3.values()) * report["mean"]
        base_time = 2 * mean(r["seconds"] for r in v3.values())
        hours = 79 * (turn_time + base_time) / (3600 * LANES)
        row.update(rt=report, stage1_hours=hours, lane_hours=hours*LANES,
                   gates=dict(latency=report["p99"] <= 30, local_budget=hours <= 8,
                              empty_fallback=report["empty"] / report["roots"] <= .05))
    built = WORK / "probe-build.sha256"
    return dict(baselines=v3, measurements=measurements,
                hashes=dict(exe=digest(EXE) if EXE.exists() else None, v3=V3, c3=PRIOR_HASH,
                            probe_exe=built.read_text(encoding="ascii").strip() if built.is_file() else None,
                            iteration=digest(ROOT / "ops/iteration-panel-seeds.json"),
                            rules={name: digest(ROOT / "config" / path) for name, path in PROFILES.items()}))


if __name__ == "__main__":
    print(json.dumps(estimate(), sort_keys=True))

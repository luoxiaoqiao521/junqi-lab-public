"""Run paired v3 continuations for the recorded no-world roots rescued by 64 attempts."""

import json
from pathlib import Path

import rt2_followup as follow
from rt2_design import read
from c2_paired_evidence import labels

rt = follow.rt
WORK = follow.WORK / "p2"


def roots(fingerprint):
    before = rt.records(follow.probe.WORK / "probe-prefix.jsonl")
    after = follow.indexed(WORK.parent / "double.jsonl", ("seed", "focal"), fingerprint)
    rescued = {}
    for (seed, focal, _), row in before.items():
        for old, new in zip(row["rt"], after[seed, focal]["rt"], strict=True):
            if (old["ply"], old["actor"], old["old"]) != (new["ply"], new["actor"], new["old"]):
                raise ValueError("P2 replay root mismatch")
            if old["empty"] and not new["empty"]:
                rescued[seed, focal, old["ply"]] = dict(old=old["new"], new=new["new"])
    original_empty = sum(root["empty"] for row in before.values() for root in row["rt"])
    return rescued, original_empty


def main():
    manifest = WORK.parent / "inputs.json"
    if follow.configure() != read(manifest):
        raise ValueError("P2 continuation input provenance differs")
    fingerprint = rt.digest(manifest)
    rescued, original_empty = roots(fingerprint)
    points = {key: root for key, root in rescued.items() if root["old"] != root["new"]}
    shadow = follow.indexed(WORK.parent / "shadow.jsonl", ("seed", "focal"), fingerprint)
    (WORK / "branches").mkdir(parents=True, exist_ok=True)
    follow.WORK = rt.WORK = WORK
    keys = [(*key, repeat, arm) for key in sorted(points) for repeat in range(follow.REPEATS)
            for arm in ("old", "new")]
    pin = WORK / "inputs.json"
    current = dict(parent=fingerprint, diagnostic=rt.digest(WORK.parent / "double.jsonl"),
                   replay=rt.digest(WORK.parent / "shadow.jsonl"), script=rt.digest(Path(__file__)))
    if not pin.is_file():
        rt.save(pin, current)
    elif current != read(pin):
        raise ValueError("P2 replicate inputs changed")
    def action(*key):
        return follow.branch_leg(*key, shadow, points)
    rows = follow.run_queue(WORK / "branch.jsonl", ("seed", "focal", "ply", "repeat", "arm"),
                            keys, action, rt.digest(pin))
    lo, hi = 0., 0.
    for key in points:
        for repeat in range(follow.REPEATS):
            _, alo, ahi = labels(rows[*key, repeat, "old"])
            _, blo, bhi = labels(rows[*key, repeat, "new"])
            lo += blo-ahi
            hi += bhi-alo
    denom = follow.REPEATS * len(rescued)
    problem_denom = follow.REPEATS * original_empty
    result = dict(original_empty=original_empty, rescued=len(rescued), changed=len(points),
                  continuations=len(rows), repeats=follow.REPEATS,
                  bounds_per_rescue=[lo/denom, hi/denom], gain_per_rescue=(lo+hi)/(2*denom),
                  bounds_per_original_empty=[lo/problem_denom, hi/problem_denom],
                  gain_per_original_empty=(lo+hi)/(2*problem_denom),
                  gain_per_changed=(lo+hi)/(2*follow.REPEATS*len(points)) if points else None,
                  supporting_layouts=len({key[0] for key in points}))
    rt.save(WORK / "result.json", result)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()

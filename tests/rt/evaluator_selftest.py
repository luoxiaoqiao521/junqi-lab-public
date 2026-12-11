"""Exercise identical arms, repeatable non-identical arms, and frozen v3 prefix replay."""

from argparse import ArgumentParser
from collections import defaultdict
import json
from types import SimpleNamespace
from time import perf_counter

import clockwise_probe as probe
import rt2_followup as follow
from rt2_variant_harness import WORK, build, rt
from rt2_variant_stats import score_tags, summarize
from rt2_variant_trial import arm, branch_leg, collect, decisive_reply, lock_inputs, shadow_leg

STUDENT = rt.STUDENT
FIELDS = ("seed", "focal", "ply", "repeat", "arm")


def fixture(name, control, candidate, seeds):
    path = WORK / name
    (path / "specs").mkdir(parents=True, exist_ok=True)
    fingerprint = lock_inputs(path, control, candidate, "mixed", seeds, "self-test")
    start = perf_counter()
    collect(path, seeds, "mixed", control, candidate, fingerprint)
    rt.save(path / "timing.json", dict(layouts=len(seeds), seconds=perf_counter()-start,
                                       fingerprint=fingerprint))
    return path, fingerprint, summarize([name], .05)


def identical(control, seeds):
    path, fingerprint, summary = fixture("selftest-identical", control, control, seeds[:2])
    row = summary["estimate_per_game"]
    if summary["changed"] or row["mean"] != 0 or row["interval"] != [0, 0]:
        raise ValueError("identical policy arms differ")
    shadow = follow.indexed(path / "shadow.jsonl", ("seed", "focal"), fingerprint)
    seed, focal = seeds[0], 0
    point = shadow[seed, focal]["rt"][0]
    key = (seed, focal, point["ply"])
    branches = [branch_leg(*key, 0, label, path, shadow, {key: point}, control, control)
                for label in ("old", "new")]
    fields = ("events_sha256", "result", "plies", "reply")
    if any(branches[0][field] != branches[1][field] for field in fields):
        raise ValueError("identical forced move did not replay identically")
    return dict(summary, identical_forced_branches=2)


def different(control, candidate, seeds):
    a, hash_a, first = fixture("selftest-different-a", control, candidate, seeds)
    b, hash_b, second = fixture("selftest-different-b", control, candidate, seeds)
    comparable = ("estimate_per_game", "estimate_per_move", "roots", "changed", "continuations", "tags")
    if first["estimate_per_game"]["mean"] in (0, None) or any(first[key] != second[key] for key in comparable):
        raise ValueError("T1 versus flag-route did not give a reproducible nonzero estimate")
    one = follow.indexed(a / "branch.jsonl", FIELDS, hash_a)
    two = follow.indexed(b / "branch.jsonl", FIELDS, hash_b)
    if (one.keys() != two.keys() or any(one[key]["events_sha256"] != two[key]["events_sha256"] for key in one)):
        raise ValueError("fixture paired trajectories are not reproducible")
    return dict(first, reproducible_branch_trajectories=len(one))


def frozen_v3(control, candidate, seeds):
    path = WORK / "selftest-v3"
    (path / "specs").mkdir(parents=True, exist_ok=True)
    seed, focal = seeds[0], 0
    row = shadow_leg(seed, focal, "v3", control, candidate, path, prefix=True)
    points = [point for point in row["rt"] if point["old"] != point["new"]]
    if not points:
        raise ValueError("frozen v3 replay fixture did not supply a divergence")
    point = points[0]
    key = (seed, focal, point["ply"])
    rows = [branch_leg(*key, i, label, path, {(seed, focal): row}, {key: point}, control, candidate)
            for i in range(2) for label in ("old", "new")]
    evidence = dict(roots=len(row["rt"]), changes=len(points), branch_games=len(rows), ply=point["ply"],
                    trajectory_sha256=row["events_sha256"],
                    branches=[{k: leg[k] for k in ("arm", "repeat", "result", "reply", "events_sha256")}
                              for leg in rows])
    rt.save(path / "result.json", evidence)
    return evidence


def reply_fixture():
    for seat, expected in ((3, "enemy_next"), (2, "partner"), (1, "enemy_previous")):
        game = SimpleNamespace(events=[(1, 0), (2, seat)])
        if decisive_reply(game, 0, 0, 1) != expected or decisive_reply(game, 0, 0, 4) != "no_reply":
            raise ValueError("clockwise settlement-reply fixture does not preserve the tag")


def situation_fixture():
    point = (41, 0, 53)
    roots = {point: {"old_type": "quiet", "new_type": "hidden_contact"}}
    branches = {(*point, repeat, arm): dict(result=result, end_reason="test-fixture", focal=0, reply=reply)
                for repeat in range(follow.REPEATS)
                for arm, result, reply in (("old", 2, "enemy_next"), ("new", 1, "partner"))}
    groups = defaultdict(list)
    score_tags(groups, roots, branches)
    expected = [(41, 1.0, 1.0, 1/follow.REPEATS)] * follow.REPEATS
    for tag in ("overall", "old_move/quiet", "new_move/hidden_contact", "move_pair/quiet->hidden_contact",
                "phase/50-99", "post_settlement_reply/enemy_next->partner"):
        if groups[tag] != expected:
            raise ValueError(f"situation fixture lost tag or paired payoff: {tag}")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    probe.configure()
    if args.build:
        build()
    rt.WORK, rt.EXE = WORK, WORK / "variant_harness.exe"
    start = perf_counter()
    reply_fixture()
    situation_fixture()
    seeds = list(probe.PROBE_SEEDS[:4])
    control = arm(STUDENT, None, rt.PRIOR)
    candidate = arm("flag-route", None, rt.PRIOR)
    proof = dict(identical=identical(control, seeds), different=different(control, candidate, seeds),
                 frozen_v3=frozen_v3(control, candidate, seeds), cw_reply_fixture=True, situation_fixture=True,
                 seconds=perf_counter()-start, exe_sha256=rt.digest(rt.EXE))
    rt.save(WORK / "evaluator-selftest.json", proof)
    print(json.dumps(dict(identical=proof["identical"]["estimate_per_game"],
                          different=proof["different"]["estimate_per_game"], v3=proof["frozen_v3"],
                          seconds=proof["seconds"])), flush=True)


if __name__ == "__main__":
    main()

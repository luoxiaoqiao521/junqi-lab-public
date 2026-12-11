"""Check self-play continuation pairs through the CLI and native observation fixture."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from verify import ENGINE, OBS, ROOT, RULES, run


def request(log, ply, *args, failure=False):
    return run([ENGINE, "branch", "--log", log, "--ply", str(ply), *args], "paired branch", failure=failure)


def check_reports(reports, recorded, candidate, moves):
    seen = set()
    affected = 0
    for report in reports:
        team = report["continue_team"]
        assert report["continue_policy"] == candidate and report["continue_prior_hash"]
        assert report["prior_hash"] == "" and report["suffix_byte_identical"]
        assert report["root_moves"] == moves
        assert len(report["paired_arms"]) == len(report["arms"]) == 2
        for actual, baseline, pairs in zip(report["arms"], recorded["arms"], report["paired_arms"]):
            assert len(actual) == len(baseline) == len(pairs) == 2
            for control, original, alternate in zip(actual, baseline, pairs):
                treated = alternate["summary"]
                assert {k: control[k] for k in original} == original
                assert control["continuation_seed"] == treated["continuation_seed"]
                for summary in (control, treated):
                    frames = summary["frames"]
                    assert len(frames) == summary["plies"]-1
                    if frames:
                        assert frames[0][3] == summary["continuation_seed"]
                    for ply, (seq, seat, policy, rng, _, _) in enumerate(frames, 2):
                        uses_candidate = summary is treated and seat%2 == team
                        assert seq == ply and int(rng) >= 0
                        assert policy == (candidate if uses_candidate else "random")
                        if uses_candidate:
                            seen.add(seat)
                for before, after in zip(control["frames"], treated["frames"]):
                    assert before[:2] == after[:2] and before[3] == after[3]
                    if after[1]%2 == team:
                        affected += before[4:] != after[4:]
                        break
                    assert before == after
    assert seen == set(range(4))
    assert affected > 0, "no same-seed first decision changed"


def fixture(scratch):
    log = scratch / "recorded.jsonl"
    different = scratch / "alternative.jsonl"
    seed, candidate = "42", "flag-route-belief"
    run([ENGINE, "simulate", seed, log, RULES, OBS], "generate recorded policy")
    run([ENGINE, "simulate", seed, different, RULES, OBS, "heuristic-all"], "generate alternative move")
    rows = list(map(json.loads, log.read_bytes().splitlines()))[1:]
    actor, origin, target = rows[1]["event"][:3]
    alternative = json.loads(different.read_bytes().splitlines()[2])["event"][:3]
    assert alternative[0] == actor and alternative[1:] != [origin, target], "fixture needs two distinct first moves"
    prior = scratch / "synthetic-prior.json"
    prior.write_text(json.dumps(dict(counts=[[0]*12 for _ in range(25)], alpha=8, shrinkage=32)), encoding="utf-8")
    args = ["--move", f"{alternative[1]},{alternative[2]}", "--continuations", "2", "--prior", prior]
    recorded = json.loads(request(log, 1, *args))
    paired_args = [*args, "--continue-policy", candidate]
    initial = request(log, 1, *paired_args)
    assert initial == request(log, 1, *paired_args)
    default = json.loads(initial)
    opposite = json.loads(request(log, 1, *paired_args, "--continue-seat", str((actor+1)%4)))
    assert initial == request(log, 1, *paired_args, "--continue-seat", str((actor+2)%4))
    assert (default["continue_team"], opposite["continue_team"]) == (actor%2, 1-actor%2)

    check_reports((default, opposite), recorded, candidate, [[origin, target], alternative[1:]])
    original = default["arms"][0][0]
    assert [f[1:2]+f[4:] for f in original["frames"]] == [row["event"][:3] for row in rows[2:]]
    unchanged = json.loads(request(log, 1, *args, "--continue-policy", "random"))
    assert unchanged["arms"] == [[p["summary"] for p in arm] for arm in unchanged["paired_arms"]]
    assert all(not pair["flags"] for arm in unchanged["paired_arms"] for pair in arm)
    last = json.loads(request(log, rows[-1]["seq"], "--continue-policy", candidate))
    assert last["arms"][0][0] == last["paired_arms"][0][0]["summary"]
    assert last["arms"][0][0]["frames"] == []
    empty = json.loads(request(log, 1, "--continue-policy", candidate, "--continuations", "0"))
    assert empty["arms"] == empty["paired_arms"] == [[]]
    assert "requires --continue-policy" in request(log, 1, "--continue-seat", "0", failure=True)
    return sha256(initial).hexdigest()


def two_seat_fixture(scratch):
    log = scratch / "two-seats.jsonl"
    run([ENGINE, "simulate-single", "17", log, RULES, OBS], "generate two-seat self-play")
    args = ["--continue-policy", "heuristic-all", "--continue-seat"]
    result = json.loads(request(log, 1, *args, "2"))
    frames = result["paired_arms"][0][0]["summary"]["frames"]
    assert result["continue_team"] == 1 and {f[1] for f in frames} == {0, 2}
    assert all(f[2] == ("heuristic-all" if f[1] == 2 else "random") for f in frames)
    assert "seat does not participate" in request(log, 1, *args, "1", failure=True)


def main():
    start = perf_counter()
    native = run([ROOT / "build/br_branch.exe", "--continuation"], "continuation isolation fixture")
    assert b"16/16" in native
    with TemporaryDirectory(prefix="junqi-brc-") as folder:
        paired_hash = fixture(Path(folder))
        two_seat_fixture(Path(folder))
    print(json.dumps({"gates": {"paired_bytes": True, "routing_and_elimination": True, "isolation": True},
                      "isolation": "16/16", "sha256": paired_hash, "seconds": round(perf_counter()-start, 3)}))


if __name__ == "__main__":
    main()

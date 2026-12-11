"""Verify the ladder through the production CLI using a fixed synthetic panel."""
import hashlib
import json
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "build/junqi.exe"
RULES = "config/ruleset.json"
PRIOR = ROOT / "data/derived/c3-human-layout-prior/marginal.json"
PRIOR_SHA256 = "98fa59622f21b7a6d180aa8b6e7df07aad535c8b0e9b87ee254527cb0aa8ffbf"
SEED = "20261208"
COUNT = 10_000
CATEGORIES = ("last-flag", "last-mover", "multiple", "flag-continues", "L1-delayed")
POLICIES = ("flag-route", "flag-route-evidence", "flag-route-belief", "heuristic-3")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_row(row):
    pieces = {node: (seat, rank) for node, seat, rank in row["pieces"]}
    assert len(pieces) == len(row["pieces"])
    turn, category = row["turn"], row["category"]
    assert row["schema"] == 1 and row["engine"] and row["rules"] == RULES
    assert row["rules_hash"] and row["observation_hash"] and row["seed"] == int(SEED)
    assert category in CATEGORIES and 0 <= turn < 4
    counts = Counter(seat for seat, _ in pieces.values())
    assert all(1 <= count <= 4 for count in counts.values())
    origin, target = row["case_move"]
    assert pieces[origin][0] == turn
    assert pieces[target][0] % 2 != turn % 2
    assert pieces[target][1] == (3 if category in ("last-mover", "L1-delayed") else 0)
    assert row["passed"] and row["selected"] is not None
    winners = row["winning"]
    if category in CATEGORIES[:3]:
        assert row["case_move"] in winners and row["selected"] in winners
        assert (len(winners) > 1) == (category == "multiple")
        assert len(counts) == 3
    else:
        assert not winners and len(counts) == 4
    return (category, turn, pieces[origin][1])


def sweep(policy, output):
    args = [ENGINE, "ladder", "--generate", str(COUNT), "--seed", SEED, "--policy", policy, "--rules", RULES]
    if policy == "flag-route-belief":
        args += ["--prior", PRIOR]
    with output.open("xb") as stream:
        subprocess.run(args, cwd=ROOT, stdout=stream, check=True)
    coverage, occupants, seen, matches = Counter(), Counter(), set(), Counter()
    panel = hashlib.sha256()
    with output.open(encoding="utf-8") as stream:
        for seq, line in enumerate(stream):
            row = json.loads(line)
            assert row["seq"] == seq and row["policy"] == policy
            assert bool(row["prior_hash"]) == (policy == "flag-route-belief")
            coverage[verify_row(row)] += 1
            occupants.update(rank for _, _, rank in row["pieces"])
            matches[row["category"]] += row["selected"] == row["case_move"]
            key = (row["turn"], tuple(map(tuple, row["pieces"])))
            assert key not in seen
            seen.add(key)
            panel.update(json.dumps([key, row["category"], row["case_move"], row["winning"]]).encode())
    assert len(seen) == COUNT
    assert all(coverage[group, seat, rank] for group in CATEGORIES for seat in range(4) for rank in range(2, 12))
    assert len(occupants) == 12
    return {
        "panel_sha256": panel.hexdigest(),
        "log_sha256": digest(output),
        "classes": {group: sum(coverage[group, seat, rank] for seat in range(4) for rank in range(12))
                    for group in CATEGORIES},
        "coverage": {group: [[coverage[group, seat, rank] for rank in range(12)] for seat in range(4)]
                     for group in CATEGORIES},
        "occupant_ranks": occupants,
        "selected_case_move": matches,
    }


def run_local(work, *args):
    return subprocess.run([ENGINE, "ladder", *args], cwd=work, capture_output=True, text=True)


def run_position(work, position):
    path = work / "position.json"
    path.write_text(json.dumps(position), encoding="utf-8")
    return run_local(work, "--position", path)


def verify_custom_and_minimizer():
    with tempfile.TemporaryDirectory(prefix="lad-cli-") as scratch:
        work = Path(scratch)
        (work / "config").mkdir()
        for path in (RULES, "config/observation.json"):
            shutil.copyfile(ROOT / path, work / path)
        fixture = {"rules": RULES, "turn": 0, "pieces": [[26, 0, 0], [51, 0, 11], [56, 1, 0], [30, 1, 3]]}
        custom = run_position(work, fixture)
        assert custom.returncode == 0, custom.stderr
        row = json.loads(custom.stdout)
        assert row["passed"] and row["winning"] == [[51, 56]] and row["selected"] == [51, 56]
        invalid = run_position(work, dict(fixture, pieces=fixture["pieces"] + [fixture["pieces"][0]]))
        assert invalid.returncode != 0 and not invalid.stdout
        failure = run_local(work, "--generate", "40", "--policy", "random", "--seed", SEED, "--rules", RULES)
        path = work / "ladder-counterexample.json"
        assert failure.returncode == 1 and path.is_file(), failure.stderr
        last = json.loads(failure.stdout.splitlines()[-1])
        reduced = json.loads(path.read_text(encoding="utf-8"))
        assert reduced["winning"] and not reduced["passed"] and len(reduced["pieces"]) < len(last["pieces"])
        path.rename(work / "original-counterexample.json")
        replay = run_position(work, reduced)
        row = json.loads(replay.stdout)
        assert replay.returncode == 1 and path.is_file()
        assert row["selected"] == reduced["selected"] and row["winning"] == reduced["winning"]
        assert not row["passed"]
        for index in range(len(reduced["pieces"])):
            cut = reduced["pieces"][:index] + reduced["pieces"][index + 1:]
            candidate = run_position(work, dict(reduced, pieces=cut))
            if candidate.stdout:
                assert candidate.returncode == 0 and json.loads(candidate.stdout)["passed"]
            else:
                assert candidate.returncode != 0 and "invalid position" in candidate.stderr
        return {"original": len(last["pieces"]), "minimal": len(reduced["pieces"])}


def main():
    assert digest(PRIOR) == PRIOR_SHA256
    subprocess.run([ROOT / "build/lad_ladder.exe", RULES], cwd=ROOT, check=True)
    minimal = verify_custom_and_minimizer()
    artifact = Path(tempfile.mkdtemp(prefix="lad-panel-", dir=ROOT / "build"))
    arms = {name: sweep(name, artifact / (name + ".jsonl")) for name in POLICIES}
    first = arms[POLICIES[0]]
    assert len({arm["panel_sha256"] for arm in arms.values()}) == 1
    evidence = {"gates": {"custom": True, "counterexample": True, "fixed_panel": True, "all_wins_selected": True},
                "positions": COUNT, "arms": arms, "minimal_counterexample_sizes": minimal,
                "zero_attacker_ranks": {"0": "flag cannot move", "1": "mine cannot move"},
                "prior_sha256": PRIOR_SHA256, "engine_sha256": digest(ENGINE)}
    (artifact / "coverage.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"gates": evidence["gates"], "positions": COUNT, "classes": first["classes"],
                      "wins_per_arm": sum(first["classes"][group] for group in CATEGORIES[:3]),
                      "panel_sha256": first["panel_sha256"], "engine_sha256": evidence["engine_sha256"],
                      "artifacts": str(artifact.relative_to(ROOT)), "minimal_counterexample_sizes": minimal}))


if __name__ == "__main__":
    main()

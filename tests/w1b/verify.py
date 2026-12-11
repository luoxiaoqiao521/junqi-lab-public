"""Verify both ladder levels on four fixed-policy synthetic panels."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "lad"))
from verify import ENGINE, POLICIES, PRIOR, PRIOR_SHA256, digest, sweep

COUNT, SEED = 10_000, "20261209"
CASES = ("exposed-flag", "vacated-blocker", "retreat-to-camp", "already-lost")


def run_level_two(policy, work):
    cmd = [ENGINE, "ladder", "--level", "2", "--generate", str(COUNT), "--seed", SEED, "--policy", policy,
           "--rules", "config/ruleset-selfplay.json"]
    if policy=="flag-route-belief":
        cmd += ["--prior", PRIOR]
    output = work / f"level2-{policy}.jsonl"
    with output.open("xb") as stream:
        subprocess.run(cmd, check=True, stdout=stream, cwd=ROOT)
    seen, coverage, panel = set(), Counter(), sha256()
    with output.open(encoding="ascii") as stream:
        for index, line in enumerate(stream):
            row = json.loads(line)
            assert (row["seq"], row["policy"], row["seed"]) == (index, policy, int(SEED))
            assert row["schema"]==1 and row["rules"]=="config/ruleset-selfplay.json"
            assert row["rules_hash"] and row["observation_hash"]
            assert bool(row["prior_hash"])==(policy=="flag-route-belief")
            assert row["passed"] and not row["winning"] and row["selected"] in row["eligible"]
            category = row["category"]
            assert row["already_lost"]==(category=="already-lost")
            assert row["risk"]==(1 if row["already_lost"] else 2)
            assert row["case_move"] not in row["eligible"]
            pieces = {node: (seat, rank) for node, seat, rank in row["pieces"]}
            owner, rank = pieces[row["case_move"][0]]
            assert owner==row["turn"]
            coverage[category, owner, rank] += 1
            position = (owner, tuple(map(tuple, row["pieces"])))
            assert position not in seen
            seen.add(position)
            panel.update(json.dumps([position, category, row["case_move"], row["eligible"]]).encode("ascii"))
    assert len(seen)==COUNT and all(coverage[category, seat, rank] for category in CASES
                                    for seat in range(4) for rank in range(2,12))
    return dict(panel_sha256=panel.hexdigest(), log_sha256=digest(output),
                cases={group: sum(n for key,n in coverage.items() if key[0]==group) for group in CASES},
                strata=len(coverage), wrong_choices=0)


def check_minimizer(work):
    root = work / "counterexample"
    (root / "config").mkdir(parents=True)
    for name in ("ruleset-selfplay.json", "observation.json"):
        (root / "config" / name).write_bytes((ROOT / "config" / name).read_bytes())
    prefix = [ENGINE, "ladder", "--level", "2", "--policy", "random", "--seed", SEED]
    failure = subprocess.run([*prefix, "--generate", "40", "--rules", "config/ruleset-selfplay.json"],
                             cwd=root, capture_output=True)
    assert failure.returncode==1 and failure.stdout
    original = json.loads(failure.stdout.splitlines()[-1])
    path = root / "ladder-counterexample.json"
    reduced = json.loads(path.read_bytes())
    assert original["risk"] in (1,2) and reduced["risk"] in (1,2)
    assert not reduced["passed"] and len(reduced["pieces"])<=len(original["pieces"])
    position = root / "reduced.json"
    path.rename(position)
    replay = subprocess.run([*prefix, "--position", position], cwd=root, capture_output=True)
    assert replay.returncode==1
    row = json.loads(replay.stdout)
    assert row["selected"]==reduced["selected"] and row["eligible"]==reduced["eligible"]
    return dict(original=len(original["pieces"]), reduced=len(reduced["pieces"]))


def main():
    assert digest(PRIOR)==PRIOR_SHA256
    work = Path(mkdtemp(prefix="w1b-ladder-", dir=ROOT / "build"))
    level_one = {policy: sweep(policy, work / f"level1-{policy}.jsonl") for policy in POLICIES}
    level_two = {policy: run_level_two(policy, work) for policy in POLICIES}
    minimized = check_minimizer(work)
    for arms in (level_one, level_two):
        assert len({row["panel_sha256"] for row in arms.values()})==1
    assert all(sum(row["classes"].values())==COUNT and sum(row["classes"][group] for group in
               ("last-flag", "last-mover", "multiple"))==6000 for row in level_one.values())
    print(json.dumps(dict(gates=dict(level1=True, level2=True, same_panels=True, counterexample=True),
                          level1={key: dict(wins=6000, panel_sha256=row["panel_sha256"], log_sha256=row["log_sha256"])
                                  for key, row in level_one.items()},
                          level2=level_two, minimized=minimized, engine_sha256=digest(ENGINE),
                          artifacts=str(work.relative_to(ROOT))),
                     sort_keys=True))


if __name__ == "__main__":
    main()

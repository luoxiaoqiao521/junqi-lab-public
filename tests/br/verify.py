"""Run BR acceptance locally. Human inputs and archived frames stay in the subprocess and scratch directory."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "build/junqi.exe"
RULES = ROOT / "config/ruleset-selfplay.json"
OBS = ROOT / "config/observation.json"
PRIOR = ROOT / "data/derived/c3-human-layout-prior/marginal.json"
BASELINE = None
BRANCH_BYTES = sha256()
BYTE_CASES = 0


def run(args, context, *, failure=False):
    result = subprocess.run(args, cwd=ROOT, capture_output=True)
    if failure:
        assert result.returncode != 0 and not result.stdout, context
        return result.stderr.decode("utf-8")
    if result.returncode != 0:
        # Never print a subprocess command, input path, or archive contents.
        category = result.stderr.decode("utf-8").rsplit("ERROR: ", 1)[-1].strip()
        if "cannot open " in category or "prior" in category:
            category = "input/asset unavailable"
        raise AssertionError(f"{context}: exit {result.returncode} ({category})")
    return result.stdout


def branch(path, ply, *args):
    global BYTE_CASES
    command = ["branch", "--log", path, "--ply", str(ply), *args]
    output = run([ENGINE, *command], f"branch ply {ply}")
    if BASELINE:
        assert output == run([BASELINE, *command], "baseline branch"), f"branch bytes at ply {ply}"
        BRANCH_BYTES.update(output)
        BYTE_CASES += 1
    return json.loads(output)


def selfplay(scratch, rng):
    roots = []
    for index in range(20):
        policy = ("random", "heuristic-all", "flag-route", "flag-route-belief")[index % 4]
        log = scratch / f"selfplay-{index}.jsonl"
        prior = [PRIOR] if policy == "flag-route-belief" else []
        seed = str(rng.getrandbits(64))
        mode = ("simulate", "simulate-single", "simulate-dual", "simulate-full")[(index // 4) % 4]
        run([ENGINE, mode, seed, log, RULES, OBS, policy, *prior], "generate self-play")
        rows = list(map(json.loads, log.read_bytes().splitlines()))[1:]
        roots.extend((log, ply, rows, prior, seed) for ply in rng.sample(range(1, len(rows)), 10))
    saw_quiet_limit = False
    for index, (log, ply, rows, prior, seed) in enumerate(roots):
        args = ["--prior", *prior] if prior else []
        actor, origin, target = rows[ply]["event"][:3]
        if index == 0:
            args.extend(["--move", f"{origin},{target}", "--continuations", "2"])
        result = branch(log, ply, *args)
        assert result["reproduced"] and result["suffix_byte_identical"] and result["seed"] == seed
        assert result["seat"] == actor and result["quiet_clock"] == rows[ply-1]["no_progress"]
        first = result["arms"][0][0]
        assert first["plies"] == rows[-1]["seq"] - ply + 1 and first["result"] == rows[-1]["result"]
        teams = [[0], [2]] if rows[0]["out"][1] else [[0, 2], [1, 3]]
        team = next(t for t in teams if actor in t)
        expected = next((r["event"][:3] for r in rows[ply+1:] if r["event"][0] not in team), None)
        assert first["first_opponent_reply"] == expected
        delta = [rows[-1]["seats"].count(s) - rows[ply-1]["seats"].count(s) for s in range(4)]
        assert first["piece_delta"] == delta
        if index == 0:
            assert result["arms"][0] == result["arms"][1] and result == branch(log, ply, *args)
        if not saw_quiet_limit and rows[-1]["no_progress"] == 70:
            last = branch(log, rows[-1]["seq"], *(args[:2] if prior else []))
            assert last["quiet_clock"] == 69 and last["arms"][0][0]["end_reason"] == "no_progress_draw"
            saw_quiet_limit = True
    assert saw_quiet_limit
    log, ply, _, _, _ = roots[0]
    line = log.read_bytes().splitlines(keepends=True)
    damaged = scratch / "tampered.jsonl"
    line[-1] = line[-1].replace(b'"type"', b'"extra"')
    damaged.write_bytes(b"".join(line))
    error = run([ENGINE, "branch", "--log", damaged, "--ply", str(ply)], "tampered replay", failure=True)
    assert "复现失败" in error
    override_source = scratch / "override.jsonl"
    run([ENGINE, "simulate", "42", override_source, RULES, OBS], "generate override fixture")
    mismatch = run([ENGINE, "branch", "--log", override_source, "--ply", "17", "--policy", "heuristic-all"],
                   "override mismatch", failure=True)
    assert "复现失败" in mismatch
    return len(roots)


def archive(scratch, asset_root):
    teachers = list((asset_root / "data/derived").rglob("teacher.jsonl.gz"))
    assert len(teachers) == 1, "local archive evidence missing"
    with gzip.open(teachers[0], "rt", encoding="utf-8") as stream:
        games = [json.loads(line) for line in stream]
    sample = random.Random(921).sample([game for game in games if game["plies"] >= 5], 20)
    active_path = ROOT / "config/active_player.json"
    active = json.loads(active_path.read_bytes()) if active_path.is_file() else {
        "policy": "flag-route-belief", "prior": "c3"
    }
    roots = controls = 0
    for index, game in enumerate(sample):
        raw = scratch / f"case-{index}.dat"
        raw.write_bytes(bytes.fromhex(game["tape"]))
        log = scratch / f"case-{index}.jsonl"
        run([ENGINE, "import-jgs", raw, log, RULES, OBS], "archive import")
        frames = list(map(json.loads, log.read_bytes().splitlines()))
        n = game["plies"]
        controls += len(frames[0]["source_controls"])
        assert len(frames) == n + 2
        for ply in (1, n // 4 + 1, n // 2 + 1, 3 * n // 4 + 1, n):
            result = branch(raw, ply, "--continuations", "0")
            assert result["reproduced"] and result["arms"] == [[]]
            assert result["quiet_clock"] == frames[ply]["no_progress"]
            assert result["seat"] == frames[ply]["turn"]
            assert result["seed"] != "0" and active["policy"] in result["substitute_players"]
            assert bool(result["prior_hash"]) == (active["prior"] == "c3")
            assert {"truth", "layouts", "source_tape", "original_move"}.isdisjoint(result)
            roots += 1
        if index == 0:
            a = branch(raw, n, "--seed", "987654321")
            b = branch(log, n, "--seed", "987654321")
            assert a == b and a["seed"] == "987654321" and len(a["arms"][0]) == 1
            assert result == branch(log, n, "--continuations", "0")
            override = branch(raw, n, "--seed", "12", "--policy", "random")
            assert override["substitute_players"] == ["random"] * 4 and override["seed"] == "12"
            assert a["note"] == "续局由替代棋手完成，非原真人"
    return len(sample), roots, controls


def main():
    global BASELINE
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--archive-root", type=Path, default=ROOT)
    options = parser.parse_args()
    BASELINE = options.baseline.resolve() if options.baseline else None
    started = perf_counter()
    run([ROOT / "build/br_branch.exe"], "clock fixture")
    with TemporaryDirectory(prefix="junqi-br-") as folder:
        scratch = Path(folder)
        matched = selfplay(scratch, random.Random(130881))
        games, archival, controls = archive(scratch, options.archive_root)
    baseline = {"byte_cases": BYTE_CASES, "branch_sha256": BRANCH_BYTES.hexdigest()} if BASELINE else {}
    print(json.dumps({"gates": {"clock": True, "selfplay_suffix": matched == 200, "archive": archival == 100},
                      "selfplay_roots": matched, "archive_games": games, "archive_roots": archival,
                      "archive_controls": controls, "seconds": round(perf_counter() - started, 3), **baseline}))


if __name__ == "__main__":
    main()

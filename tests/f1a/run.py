"""Generate and verify F1a samples locally. Run via tools/cpu_lock.py."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import Struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from samples import HEADER, TAIL, read_samples

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / name) for name in ("tests", "sim", "tools")]

from chain_h_factors import HUMAN, human_games
from frozen_gates import frozen_gates
from selfplay_arena_samples import read_samples as read_arena_samples

ENGINE = ROOT / "build/junqi.exe"
NATIVE = ROOT / "build/f1a_positions.exe"
RULES = ROOT / "config/ruleset-selfplay.json"
ARCHIVE_RULES = ROOT / "config/ruleset.json"
OBS = ROOT / "config/observation.json"
TEACHER_SHA = "2911f0f6adef900b8f9b85567c718534eae5749a947bb4b8316835f7a3774a6c"
FIRST_SEED, GAMES = 1800000, 24
POLICIES = ["heuristic-all"] * 4


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run_native(args, *, payload=None):
    started = perf_counter()
    process = subprocess.run([NATIVE, *args], input=payload, capture_output=True, timeout=1100)
    if process.returncode:
        raise RuntimeError("F1a native command failed")
    lines = process.stdout.decode("ascii").splitlines()
    for line in lines[:-1]:
        if line.startswith("PASS rotation="):
            print(line)
    return json.loads(lines[-1]), perf_counter() - started


def verify_samples(path, report, source):
    meta, rows = read_samples(path, schema_hash=int(report["schema_hash"]))
    assert meta[0] == report["feature_count"] and meta[2] == report["rows"]
    assert meta[2] == 2 * report["roots"]
    assert 0 <= report["ts_proved"] <= report["ts_attempted"] <= report["roots"]
    assert report["ts_exhausted"] <= report["ts_attempted"] - report["ts_proved"]
    families = set()
    proofs = truncated = 0
    for direct, rotated in zip(rows, rows, strict=True):
        assert direct.source == source == rotated.source and direct.ply % 4 == 0
        assert direct.features[:24] == rotated.features[:24]
        assert direct.features[24:40] == rotated.features[32:40] + rotated.features[24:32]
        assert direct.features[40:48] == rotated.features[44:48] + rotated.features[40:44]
        assert direct.features[48:52] == rotated.features[50:52] + rotated.features[48:50]
        assert direct.features[52:78] == rotated.features[52:78]
        assert direct.features[78:82] == rotated.features[80:82] + rotated.features[78:80]
        assert direct.features[82:86] == rotated.features[84:86] + rotated.features[82:84]
        assert direct.features[86:] == rotated.features[86:]
        assert direct.seat == (rotated.seat + 2) % 4
        assert direct.score == rotated.score and direct.remaining == rotated.remaining
        assert direct.ts_proof == rotated.ts_proof and direct.stage == rotated.stage
        assert direct.family == rotated.family and direct.ply == rotated.ply
        if direct.remaining == -1:
            assert direct.score == 0.5
            truncated += 1
        proofs += direct.ts_proof != 0
        families.add(direct.family)
    assert len(families) == report["families"]
    assert proofs == report["ts_proved"] and truncated == report["truncated_roots"]


def human_request():
    if digest(HUMAN) != TEACHER_SHA:
        raise ValueError("F1a frozen teacher seal mismatch")
    games = list(human_games())
    assert len(games) == 913
    assert all(0 <= game.family < 2**31 for game in games)
    payload = "\n".join(" ".join(map(str, (game.family, *game.wire[1:]))) for game in games)
    return (payload + "\n").encode("ascii"), games


def generate(source, name):
    started = perf_counter()
    path = ROOT / ("data/derived/f1" if source == "human" else "build/f1")
    path.mkdir(parents=True, exist_ok=True)
    binary, metadata = path / f"{name}.jqvs", path / f"{name}.json"
    if binary.exists() or metadata.exists():
        raise FileExistsError("F1a output name is already in use")
    with TemporaryDirectory(prefix="f1a-", dir=path) as staging:
        candidate = Path(staging) / "samples.jqvs"
        if source == "human":
            payload, games = human_request()
            report, seconds = run_native([candidate, "human", ARCHIVE_RULES], payload=payload)
            assert report["games"] == len(games)
            assert report["roots"] == sum((game.plies + 3) // 4 for game in games)
            assert report["families"] == len({game.family for game in games})
            report.update(teacher_sha256=TEACHER_SHA, rules_file_sha256=digest(ARCHIVE_RULES))
        else:
            report, seconds = run_native([
                candidate, "selfplay-arena", str(FIRST_SEED), str(GAMES), RULES, OBS,
                *POLICIES, "--visibility", "all", "--prior", "none",
            ])
            assert report["games"] == GAMES and report["families"] == GAMES // 4
            report.update(first_seed=FIRST_SEED, block_size=4, blocks=GAMES // 4, prior="none",
                          policies=POLICIES, visibility="all", rules_file_sha256=digest(RULES),
                          observation_file_sha256=digest(OBS))
        verify_samples(candidate, report, int(source == "selfplay"))
        ts_seconds = report.pop("ts_seconds")
        report.update(source=source, format="JQVS0001", stride=4, rotations=[0, 2],
                      sample_sha256=digest(candidate), native_sha256=digest(NATIVE),
                      ts_piece_limit=12, ts_depth=4, ts_node_budget=5000)
        manifest = Path(staging) / "manifest.json"
        manifest.write_text(json.dumps(report, sort_keys=True) + "\n", encoding="ascii")
        candidate.rename(binary)
        manifest.rename(metadata)
    print(json.dumps(dict(report, seconds=perf_counter() - started, native_seconds=seconds,
                          ts_seconds=ts_seconds), sort_keys=True))


def roundtrip(folder):
    path = folder / "fixture.jqvs"
    report, _ = run_native([path, "fixtures", RULES])
    verify_samples(path, report, 1)
    (width, schema, count), rows = read_samples(path)
    rows = list(rows)
    # These are the stored scores, including the truncated-row placeholder.
    assert count == 4 and [r.score for r in rows] == [1, 1, 0.5, 0.5]
    assert [r.remaining for r in rows] == [1, 1, -1, -1]
    assert [r.family for r in rows] == [19, 19, 20, 20]
    assert all(r.stage == 20 and r.ply == 0 and r.ts_proof == 0 for r in rows)
    row = Struct(f"<{width}f{TAIL}")
    encoded = HEADER.pack(b"JQVS0001", width, schema, count)
    for r in rows:
        encoded += row.pack(*r.features, r.score, r.remaining, r.ts_proof, r.stage, r.family,
                            r.source, r.seat, r.ply)
    assert encoded == path.read_bytes()
    malformed = folder / "invalid.jqvs"
    for data in (encoded[:-1], encoded + b"\0", b"BADVS001" + encoded[8:]):
        malformed.write_bytes(data)
        try:
            read_samples(malformed)
        except ValueError:
            continue
        raise AssertionError("malformed sample accepted")
    print(json.dumps(dict(roundtrip="PASS", feature_count=width, schema_hash=f"{schema:016x}")))


def arena_regression(folder):
    baseline = ROOT / "build/f1/baseline.exe"
    baseline_output = None
    for engine, option, name in [
        (baseline, [], "before"), (ENGINE, [], "default"), (ENGINE, ["--visibility", "own"], "own"),
    ]:
        samples = folder / name
        args = [engine, "selfplay-arena", "42", "2", RULES, OBS, *POLICIES, "--prior", "none"]
        output = subprocess.check_output([*args, "--samples", samples, *option], timeout=60)
        raw = [(samples / f"{i}.jqas").read_bytes() for i in range(2)]
        if name == "before":
            baseline_output = output, raw
        if name in ("default", "own"):
            assert (output, raw) == baseline_output
        _, rows = read_arena_samples(samples / "0.jqas")
        assert sum(rank >= 0 for _, rank in rows[0]["cells"]) == 25
    for mode in ("ally", "all"):
        option = ["--visibility", mode]
        output = subprocess.check_output([*args, *option], timeout=60)
        assert len(output.splitlines()) == 2
        if mode == "all":
            assert output != baseline_output[0]
        samples = folder / mode
        reject = subprocess.run([*args, *option, "--samples", samples], capture_output=True)
        assert reject.returncode and not samples.exists() and b"JQARENA1" in reject.stderr
    reject = subprocess.run([*args, "--visibility", "invalid"], capture_output=True)
    assert reject.returncode and b"invalid arena visibility" in reject.stderr
    print(json.dumps(dict(arena="PASS", games_per_mode=2, byte_equal_modes=["default", "own"],
                          baseline_sha256=digest(baseline),
                          baseline_output_sha256=sha256(baseline_output[0]).hexdigest())))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["human", "selfplay", "fixtures", "frozen"])
    parser.add_argument("--name", choices=["positions", "repeat"], default="positions")
    args = parser.parse_args()
    if args.mode == "fixtures":
        with TemporaryDirectory(prefix="f1a-fixtures-") as staging:
            roundtrip(Path(staging))
            arena_regression(Path(staging))
    elif args.mode == "frozen":
        started = perf_counter()
        gates = frozen_gates()
        passed = sum(gate["pass"] for gate in gates.values())
        print(json.dumps(dict(frozen=passed, total=len(gates), seconds=perf_counter()-started,
                              failed=[name for name, gate in gates.items() if not gate["pass"]])))
        assert passed == len(gates) == 11
    else:
        generate(args.mode, args.name)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Keep private request bytes and artifacts out of tracebacks and command errors.
        sys.exit("F1a validation failed")

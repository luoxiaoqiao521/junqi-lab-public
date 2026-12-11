"""Check the BC pilot artifacts and recompute the receipt table from raw pairs."""

import json
from math import isclose, isfinite
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/bc"))
from analysis import receipt_stats, summarize
from pilot import RAW, TIMING, WORK, atomic, digest, fingerprints, settings

RECEIPT = ROOT / "docs/REPORTS/bc-big-capture.md"


def check_score(item):
    terms = item["terms"]
    assert len(terms) == 9 and all(map(isfinite, terms))
    assert isclose(item["static"], sum(terms[:8]), abs_tol=1e-9)
    assert isclose(item["final"], item["static"]+.58*terms[8], abs_tol=1e-9)
    assert len(item["move"]) == 2 and all(0 <= n < 129 for n in item["move"])


def check_root(root, game, cfg):
    assert 0 <= root["ply"] < len(game["moves"]) and 0 <= root["actor"] < 4
    assert root["capture"]["move"] == game["moves"][root["ply"]]
    check_score(root["capture"])
    assert root["capture"]["terms"][6] < 0 and root["capture"]["shortlist"]
    enemy_bits = 5 if root["actor"] % 2 else 10
    for key in ("origin", "landing_any", "bomb", "bigger", "equal"):
        assert 0 <= root[key] and (root[key] & enemy_bits) == root[key]
    removers = root["bomb"] | root["bigger"] | root["equal"]
    assert (removers & root["landing_any"]) == removers
    label = ("D" if root["bigger"] else "B") if root["bomb"] else (
        "C" if root["bigger"] else "E" if root["equal"] else "-")
    assert root["class"] == label
    if root["alternative"]:
        check_score(root["alternative"])
        assert root["capture"]["move"] != root["alternative"]["move"]
    pairable = label != "-" and root["alternative"] is not None
    assert ("v3" in root) == ("heuristic" in root) == pairable
    if pairable:
        assert len(root["heuristic"]) == cfg["pilot_repeats"]
        for pair in [root["v3"], *root["heuristic"]]:
            assert len(pair) == 2
            assert all(result in (1, 2, 3, 4) and ply > root["ply"] for result, ply in pair)
        # The unmodified arm must replay through the same final ply and result.
        assert root["v3"][0] == [game["result"], len(game["moves"])]


def derive():
    cfg = settings()
    games = list(map(json.loads, RAW.read_bytes().splitlines()))
    timing = json.loads(TIMING.read_bytes())
    assert timing["raw_sha256"] == digest(RAW)
    assert timing["games"] == len(games)
    assert cfg["pilot_min_games"] <= len(games) <= cfg["pilot_max_games"]
    assert timing["seconds"] <= cfg["pilot_work_seconds"] and timing["paired"] >= cfg["pilot_target_roots"]
    assert [game["seed"] for game in games] == list(range(cfg["pilot_seed"], cfg["pilot_seed"]+len(games)))
    versions = {game["revision"] for game in games}
    assert len(versions) == 1
    revision, = versions
    subprocess.run(["git", "diff", "--exit-code", "bf18299", revision, "--",
                    "core", "observe", "belief", "sim", "strategy", "private"], cwd=ROOT, check=True)
    pins = fingerprints(cfg)
    archive = WORK / "pilot-pins"
    if archive.is_dir():
        pins.update({label: digest(archive / name) for label, name in (
            ("source", "collect.cpp"), ("config", "bc-big-capture.json"), ("collector", "collect.exe"))})
    for game in games:
        assert game["schema"] == "BC0001" and game["fingerprints"] == pins
        assert game["replicates"] == cfg["pilot_repeats"] and 0 <= game["first"] < 4
        assert game["suffix_test"] in (0, 1)
        assert len(game["excluded"]) == 5 and sum(game["excluded"]) == game["big"]
        plies = [root["ply"] for root in game["roots"]]
        assert len(set(plies)) == len(plies) <= game["excluded"][0]
        for root in game["roots"]:
            check_root(root, game, cfg)
    result = summarize(games, timing, cfg)
    assert result["suffix_tests"] > 0 and result["counts"]["paired"] == timing["paired"]
    assert result["counts"]["no_counter"] >= 0
    return result


if __name__ == "__main__":
    result = derive()
    atomic(WORK / "pilot-analysis.json", result)
    if sys.argv[1:] == ["--table"]:
        print(receipt_stats(result))
    elif sys.argv[1:] == ["--export"]:
        from formal_evidence import finish_formal
        finish_formal(check_root, check_score, export=True)
    elif sys.argv[1:]:
        raise SystemExit("usage: python tests/verify/bc-big-capture.py [--table|--export]")
    else:
        assert receipt_stats(result) in RECEIPT.read_text(encoding="utf-8")
        print(f"PASS BC pilot: {result['games']} games, {result['counts']['paired']} pairs, "
              f"{result['suffix_tests']} replaced suffix checks, table recomputed")
        if (WORK / "formal-0.json").is_file():
            from formal_evidence import finish_formal
            finish_formal(check_root, check_score, export=False)

"""Verify the EG measurement gates against local, replayable evidence."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/eg"))
from run import CONFIG, PRIOR_FINGERPRINT, V3_FINGERPRINT, WORK, digest, summary


def read_panel(stage):
    path = WORK / f"{stage}.jsonl"
    if not path.is_file():
        return []
    games = [json.loads(line) for line in path.read_bytes().splitlines()]
    assert len({g["seed"] for g in games}) == len(games) == len({g["layout"] for g in games})
    tracked = json.loads(CONFIG.read_bytes())
    configs = {digest(CONFIG)}
    if stage == "small":
        for variant in WORK.glob("small-config-observed-*.json"):
            fields = json.loads(variant.read_bytes())
            assert all(fields.get(key) == value for key, value in tracked.items())
            configs.add(digest(variant))
    for game in games:
        profile = "selfplay-reveal-cw" if game["reveal"] else "selfplay-cw"
        assert game["rules_sha256"] == digest(ROOT / f"config/ruleset-{profile}.json")
        assert game["v3_sha256"] == V3_FINGERPRINT and game["prior_sha256"] == PRIOR_FINGERPRINT
        assert game["config_sha256"] in configs
        if stage == "formal":
            assert game["schema"] == "EG0002" and game["policy"] == "flag-route-belief"
        plies = [row["ply"] for row in game["roots"]]
        assert plies == sorted(set(plies)) and all(0 <= ply < game["plies"] for ply in plies)
        if game["focal"] >= 0:
            assert all(root["actor"] == game["focal"] for root in game["roots"])
            assert all(root["public"] or (root["tier"] == -1 and root["nodes"] == 0) for root in game["roots"])
    return games


def has_marker(path, marker):
    artifact = WORK / path
    return artifact.is_file() and marker in artifact.read_text(encoding="utf-8-sig")


def verify():
    config = json.loads(CONFIG.read_bytes())
    small, formal = (read_panel(stage) for stage in ("small", "formal"))
    assert {g["seed"] for g in small}.isdisjoint(g["seed"] for g in formal)
    assert {g["layout"] for g in small}.isdisjoint(g["layout"] for g in formal)
    pilot_path = WORK / "small.json"
    pilot = json.loads(pilot_path.read_bytes()) if pilot_path.is_file() else {}
    summaries = {stage: summary(panel, config[f"{stage}_positions"])
                 for stage, panel in (("small", small), ("formal", formal))}
    print(json.dumps(summaries, sort_keys=True), flush=True)
    gates = {
        "bounded_pilot": 0 < pilot.get("seconds", 0) <= 900,
        "pilot_positions": all(row["positions"] >= config["small_positions"]
                               for row in summaries["small"]["full"]["levels"]),
        "formal_positions": all(row["positions"] >= config["formal_positions"]
                                for row in summaries["formal"]["full"]["levels"]),
        "dark_prefixes": all(summaries[stage]["v3"]["games"] == 2*config["prefix_games_per_profile"]
                             for stage in ("small", "formal")),
        "proof_controls": has_marker("scout.log", "PASS tactical depth=3/2"),
        "oracle_controls": has_marker("scout.log", "PASS oracle nodes_limit="),
        "alternate_policy": has_marker("scout.log", "PASS EG alternate measured policy"),
        "fast_check": has_marker("fast-check.log", "CHECK PASS elapsed_seconds="),
        "full_check": has_marker("full-check.log", "CHECK PASS elapsed_seconds="),
        "c1": has_marker("full-check.log", "PASS C1 decision audits byte-identical"),
        "golden": has_marker("full-check.log", "golden_seed42_sha256="),
        "practice_ladder": has_marker("ladder.log", '"regression_bytes": true'),
    }
    print(json.dumps({"gates": gates, "deferred": ["after_accuracy", "fallback", "policy_isolation"]},
                     sort_keys=True))
    return all(gates.values())


if __name__ == "__main__":
    raise SystemExit(0 if verify() else 1)

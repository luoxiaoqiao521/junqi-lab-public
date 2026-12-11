"""Export and check native replays for the layout-separated confirmed cases."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from pilot import ROOT, WORK, append, digest
from verdicts import rows

EXPORTS = WORK / "confirmed"
ENGINE = ROOT / "build/junqi.exe"
BASE_OBSERVATION = ROOT / "config/observation.json"
PARTS = ("fix", "held_out")
SCORE_TERMS = ["position", "combat", "quiet_clock", "concealment", "terminal",
               "defense", "counter", "repeat", "reply"]


def cases_for(games, retests, analysis):
    records = {(game["seed"], root["ply"]): (game, root) for game in games for root in game["roots"]}
    variants = {(root["seed"], root["ply"]): root["heuristic"] for root in retests}
    cases = {part: [] for part in PARTS}
    for verdict in analysis["cases"]:
        if verdict["verdict"] == "unconfirmed":
            continue
        key = (verdict["seed"], verdict["ply"])
        game, root = records[key]
        arms = {label: root[label] for label in ("capture", "alternative", "second_capture") if label in root}
        path = f"{verdict['split']}/{game['seed']}.jsonl"
        cases[verdict["split"]].append(dict(verdict, schema="BC-CASE1", replay=path, actor=root["actor"],
                                            terms=SCORE_TERMS, arms=arms, k64_pairs=variants[key],
                                            fingerprints=game["fingerprints"], collector_revision=game["revision"],
                                            capture_rank=root["rank"], target_rank=root["target"],
                                            origin_attacked=bool(root["origin"]), origin_attacks=root["origin"],
                                            recapture_seats={k: root[k] for k in ("bomb", "bigger", "equal")}))
    return cases


def game_trace(path, game):
    header, *frames = rows(path)
    assert header["policy"] == "v3-native" and int(header["seed"]) == game["seed"]
    assert header["layouts"] == game["layout"] and header["first"] == game["first"]
    assert all(frame["views"] == [frame["truth"]]*4 for frame in frames)
    assert [frame["event"][1:3] for frame in frames[1:]] == game["moves"]
    assert frames[-1]["result"] == game["result"]
    return frames


def native_replay(path):
    subprocess.run([ENGINE, "replay", path], cwd=ROOT, check=True, timeout=30, stdout=subprocess.DEVNULL)


def export_trace(cfg, game, dest):
    with TemporaryDirectory(dir=dest.parent) as folder:
        staging = Path(folder) / dest.name
        subprocess.run([ENGINE, "simulate-full", str(game["seed"]), staging, ROOT / cfg["rules"],
                        BASE_OBSERVATION, "v3-native"], cwd=ROOT, check=True,
                       timeout=30, stdout=subprocess.DEVNULL)
        game_trace(staging, game)
        native_replay(staging)
        staging.replace(dest)


def export_panel(cfg, games, cases):
    by_seed = {game["seed"]: game for game in games}
    references = {case["replay"]: by_seed[case["seed"]] for part in PARTS for case in cases[part]}
    for part in PARTS:
        (EXPORTS / part).mkdir(parents=True, exist_ok=True)
        if (EXPORTS / part / "cases.jsonl").exists():
            raise ValueError(f"BC refusing to overwrite {part} export")
    with ThreadPoolExecutor(max_workers=cfg["lanes"]) as pool:
        for _ in pool.map(lambda item: export_trace(cfg, item[1], EXPORTS / item[0]), references.items()):
            pass
    for part in PARTS:
        manifest = EXPORTS / part / "cases.jsonl"
        with manifest.open("xb"):
            pass
        for case in cases[part]:
            append(manifest, dict(case, replay_sha256=digest(EXPORTS / case["replay"])))


def check_exports(games, cases):
    by_seed = {game["seed"]: game for game in games}
    games_by_path = defaultdict(list)
    for part in PARTS:
        actual = rows(EXPORTS / part / "cases.jsonl")
        assert len(actual) == len(cases[part])
        assert [dict(row, replay_sha256=digest(EXPORTS / row["replay"])) for row in cases[part]] == actual
        for row in actual:
            games_by_path[row["replay"]].append(row)
    fix_families, held_families = ({row["family"] for row in cases[part]} for part in PARTS)
    assert not fix_families & held_families
    for path, roots in games_by_path.items():
        frames = game_trace(EXPORTS / path, by_seed[roots[0]["seed"]])
        for root in roots:
            before, after = frames[root["ply"]:root["ply"]+2]
            played = root["arms"]["capture"]["move"]
            assert after["event"][:3] == [root["actor"], *played]
            assert before["seats"][root["arms"]["alternative"]["move"][1]] < 0
    return len(games_by_path)

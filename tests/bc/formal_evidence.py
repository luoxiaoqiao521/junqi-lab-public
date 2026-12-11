"""Verify BC formal manifests, independent streams, replay exports and report tables."""

from collections import Counter
import json
from pathlib import Path
import subprocess

import numpy as np

from exports import PARTS, cases_for, check_exports, export_panel
from formal import NOMINATIONS, validate
from pilot import ROOT, WORK, atomic, digest, fingerprints, settings
from verdicts import CLASSES, SUMMARY, formal_results, nominate, retest_results, rows, sealed_panel

RECEIPT = ROOT / "docs/REPORTS/bc-big-capture.md"


def cpu_holds():
    common = subprocess.check_output(["git", "rev-parse", "--git-common-dir"], cwd=ROOT, text=True).strip()
    log = ROOT / common / "cpu_lock_holds.jsonl"
    entries = []
    for row in rows(log):
        if Path(row["cwd"]).resolve() != ROOT:
            continue
        if "tools/run_job.py build/bc/" in row["command"]:
            token = row["command"].rsplit("/", 1)[-1].removesuffix(".json")
        elif "tests/bc/formal.py formal" in row["command"]:
            token = "formal-probe"
        else:
            continue
        if token in ("formal-0", "formal-1", "formal-2", "formal-probe", "retest-0"):
            entries.append(dict(job=token, seconds=row["seconds"], start=row["start"], end=row["end"]))
    return entries


def check_games(games, cfg, check_root, check_score):
    started = cfg["formal_seed"]
    assert [game["seed"] for game in games] == list(range(started, started+cfg["formal_layouts"]))
    pilot_families = {game["family"] for game in rows(WORK / "pilot.jsonl")}
    formal_families = {game["family"] for game in games}
    assert len(formal_families) == len(games) and not (formal_families & pilot_families)
    pins = fingerprints(cfg)
    root_cfg = dict(cfg, pilot_repeats=cfg["formal_repeats"])
    revisions = {game["revision"] for game in games}
    assert len(revisions) == 1
    revision, = revisions
    subprocess.run(["git", "diff", "--exit-code", "bf18299", revision, "--",
                    "core", "observe", "belief", "sim", "strategy", "private"], cwd=ROOT, check=True)
    for game in games:
        assert game["schema"] == "BC0002" and game["fingerprints"] == pins
        assert game["replicates"] == cfg["formal_repeats"] and 0 <= game["first"] < 4
        assert len(game["layout"]) == 4 and all(len(seat) == 25 for seat in game["layout"])
        assert len(game["excluded"]) == 5 and sum(game["excluded"]) == game["big"]
        plies = [root["ply"] for root in game["roots"]]
        assert len(set(plies)) == len(plies) <= game["excluded"][0]
        for root in game["roots"]:
            check_root(root, game, root_cfg)
            if "second_capture" in root:
                check_score(root["second_capture"])
                assert ("v3" in root and len(root["second_heuristic"]) == cfg["formal_repeats"]
                        and root["second_capture"]["move"] not in (root["alternative"]["move"],
                                                                  root["capture"]["move"]))
                for result, ply in [root["second_v3"], *root["second_heuristic"]]:
                    assert result in (1, 2, 3, 4) and ply > root["ply"]
    assert sum(game["suffix_test"] for game in games) > 0


def check_retests(games, retests, cfg, plan):
    selected = {(g["seed"], r["ply"]): r for g in games for r in g["roots"] if "heuristic" in r}
    pins = fingerprints(cfg)
    for retest, item in zip(retests, plan["requests"]):
        key = (retest["seed"], retest["ply"])
        assert key == (item["seed"], item["ply"])
        root = selected[key]
        assert retest["schema"] == "BC0003" and retest["fingerprints"] == pins
        assert retest["stream"] == cfg["retest_seed"] and retest["replicates"] == cfg["retest_repeats"]
        for field in ("actor", "class", "rank", "target", "origin", "landing_any", "bomb", "bigger",
                      "equal", "capture", "alternative"):
            assert retest[field] == root[field], (key, field)
        pairs = retest["heuristic"]
        assert len(pairs) == cfg["retest_repeats"] and all(len(pair) == 2 for pair in pairs)
        assert all(result in (1, 2, 3, 4) and ply > retest["ply"] for pair in pairs for result, ply in pair)
    spec = json.loads((WORK / "retest-0.json").read_bytes())
    assert spec["pins"]["build/bc/nominations.json"] == digest(NOMINATIONS)
    for i, checksum in enumerate(plan["formal_manifests"]):
        manifest = WORK / f"formal-{i}/manifest.jsonl"
        assert digest(manifest) == checksum and manifest.stat().st_mtime_ns <= NOMINATIONS.stat().st_mtime_ns
    assert NOMINATIONS.stat().st_mtime_ns <= (WORK / "retest-0/manifest.jsonl").stat().st_mtime_ns


def timing(cfg):
    holds = cpu_holds()
    formal = [row for row in holds if row["job"].startswith("formal")]
    retest = [row for row in holds if row["job"] == "retest-0"]
    assert {"formal-0", "formal-1", "formal-2"} <= {row["job"] for row in formal} and retest
    formal_seconds, retest_seconds = (sum(row["seconds"] for row in stage) for stage in (formal, retest))
    assert formal_seconds <= cfg["formal_lock_seconds"] and retest_seconds <= cfg["retest_lock_seconds"]
    assert all(row["seconds"] <= 1200 for row in holds)
    return dict(formal_seconds=formal_seconds, retest_seconds=retest_seconds, holds=holds)


def coverage(games):
    answered = Counter()
    for game in games:
        answered["big"] += game["big"]
        answered["audit_exclusions"] += sum(game["excluded"][1:])
        for root in game["roots"]:
            answered["counter_positive"] += 1
            if root["class"] == "-":
                answered["no_remover"] += 1
            elif "heuristic" not in root:
                answered["no_alternative"] += 1
            else:
                answered["paired"] += 1
                answered["second_capture"] += "second_capture" in root
                answered["attacked_at_origin"] += bool(root["origin"])
    return answered


def class_table(result):
    def cell(row):
        if not row["roots"]:
            return "—"
        limits = row["ci_pp"]
        interval = f"[{limits[0]:.2f}, {limits[1]:.2f}]" if limits else "不可估"
        return f"{row['mean_pp']:.2f} {interval}"

    main, second = (result["classes"][key] for key in ("quiet", "capture"))
    table = []
    for label in CLASSES:
        item = main["heuristic"][label]
        table.append(f"<tr><td>{label}</td><td>{item['roots']} / {item['supporting_layouts']}</td>"
                     f"<td>{cell(item)}</td><td>{cell(main['v3'][label])}</td>"
                     f"<td>{second['heuristic'][label]['roots']}</td>"
                     f"<td>{cell(second['heuristic'][label])}</td><td>{cell(second['v3'][label])}</td></tr>")
    return ("<table><thead><tr><th>类</th><th>主比较根／布局</th><th>对空格 随机</th><th>对空格 v3</th>"
            "<th>次比较根</th><th>对次吃子 随机</th><th>对次吃子 v3</th></tr></thead><tbody>"
            + "".join(table) + "</tbody></table>")


def retest_line(result):
    tails = result["retest"]["tails"]
    values = []
    for direction, name in (("negative", "负端"), ("positive", "正端")):
        row = tails[direction]
        values.append(f"{name} {row['roots']} 根 {row['k8_mean_pp']:.2f} → {row['k64_mean_pp']:.2f}pp，"
                      f"绝对均值回缩 {row['shrinkage_pp']:.2f}pp，跨符号 {row['sign_changes']} 根")
    counts = result["retest"]["counts"]
    for part, name in zip(PARTS, ("修复", "留出")):
        values.append(name+"组错着／好着／未确认 "+"/".join(str(counts.get(f"{part}:{kind}", 0))
                      for kind in ("blunder", "good_capture", "unconfirmed")))
    return "复测 "+ "；".join(values)+"。"


def finish_formal(check_root, check_score, *, export):
    cfg = settings()
    validate(cfg)
    games = sealed_panel("formal", range(3))
    check_games(games, cfg, check_root, check_score)
    plan = json.loads(NOMINATIONS.read_bytes())
    assert plan == nominate(games, cfg)
    retests = sealed_panel("retest", [0], allow_timeout=True)
    check_retests(games, retests, cfg, plan)
    primary = formal_results(games, cfg)
    retest = retest_results(retests, plan, cfg)
    cases = cases_for(games, retests, retest)
    if export:
        export_panel(cfg, games, cases)
    trace_count = check_exports(games, cases)
    result = dict(classes=primary, retest=retest, timing=timing(cfg), coverage=coverage(games),
                  layouts=len(games), cases={part: len(cases[part]) for part in PARTS}, trace_count=trace_count,
                  numpy=np.__version__, suffix_tests=sum(game["suffix_test"] for game in games))
    atomic(SUMMARY, result)
    if not export:
        text = RECEIPT.read_text(encoding="utf-8")
        assert class_table(result) in text and retest_line(result) in text
    print(f"PASS BC formal: {len(games)} layouts, {len(retests)} retests, {trace_count} verified replay exports")
    return result

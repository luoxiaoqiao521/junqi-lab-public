"""Recompute the V3M tables and check raw evidence, budgets, and integration logs."""

from argparse import ArgumentParser
from html import escape
import json
from pathlib import Path
import subprocess
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v3m"))
from measure import LEVELS, ROOT, WORK, eg, eg_inputs, mr, mr_verify, settings
from stats import CHECKS, project, summarize


RECEIPT = ROOT / "docs/REPORTS/v3m-full-error-map.md"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def error_map(cfg, gates):
    pilot_games, pilot_roots, seconds, checks = mr_verify.load("pilot", cfg, cfg["pilot_roots"], cfg["pilot_k"])
    gates.update(checks)
    pilot = summarize(pilot_roots, cfg, cfg["pilot_k"])
    projection = project(pilot_roots, cfg, seconds, cfg["scan_layouts"] * min(g["plies"] for g in pilot_games))
    require(mr.read(mr.WORK / "projection.json") == projection, "MR scan projection differs from pilot")
    games, roots, scan_seconds, checks = mr_verify.load("scan", cfg, projection["n"], projection["k"])
    gates.update(checks)
    interrupted = WORK / "pre-header-fix.json"
    previous = mr.read(interrupted)["secondsUpperBound"] if interrupted.is_file() else 0
    gates["scan_ticket_time"] = 0 < scan_seconds + previous <= 2400 and previous >= 0
    layouts = [row["layout"] for row in (*pilot_games, *games)]
    gates["independent_mr_layouts"] = len(layouts) == len(set(layouts))
    for panel, evidence in ((pilot_games, pilot_roots), (games, roots)):
        result = {row["seed"]: row["result"] for row in panel}
        for row in evidence:
            lineup = row["lineups"][0]
            # Keeping the original move reproduces the all-v3 source result.
            expected = result[row["seed"]]
            if row["seat"] % 2 and expected in (0, 2):
                expected = 2 - expected
            require(all(trial[0] == expected for trial in lineup["played"]), "v3 original move replay diverged")
            for trials in (*lineup["screen"], lineup["played"], lineup["alternative"]):
                require(all(value == trials[0] for value in trials), "v3 continuation varied with seed")
            require(lineup["screen"][0] == lineup["played"] and
                    lineup["screen"][lineup["best"]] == lineup["alternative"], "v3 confirmation replay diverged")
    scan = summarize(roots, cfg, projection["k"])
    gates.update(mr_verify.precision_gates(scan))
    return dict(pilot=pilot, scan=scan, projection=projection,
                seconds={"pilot": seconds, "scan": scan_seconds, "interrupted_scan_upper_bound": previous})


def ladder(cfg, gates):
    require(mr.read(eg.WORK / "inputs.json") == eg_inputs(), "EG input fingerprints differ")
    games = mr.rows(eg.WORK / "games.jsonl")
    blocks = mr.rows(eg.WORK / "blocks.jsonl")
    expected = dict(schema="EG0002", reveal=False, focal=-1, policy="v3-native", generator="v3-native",
                    rollout_sha256=None, config_sha256=eg.digest(eg.CONFIG), exe_sha256=eg.digest(eg.EXE),
                    rules_sha256=eg.digest(ROOT / cfg["rules"]), observation_sha256=eg.digest(ROOT / cfg["observation"]),
                    v3_sha256=eg.V3_FINGERPRINT, prior_sha256=eg.digest(eg.PRIOR))
    require([game["seed"] for game in games] == list(range(cfg["ladder_first_seed"],
            cfg["ladder_first_seed"] + len(games))), "EG seeds missing, duplicated or out of order")
    require(len({game["layout"] for game in games}) == len(games), "EG layout duplicated")
    for game in games:
        require(all(game[name] == value for name, value in expected.items()), "EG game fingerprint drift")
        require(game["first"] in range(4) and game["result"] in (1, 2, 3, 4)
                and 0 < game["plies"] <= cfg["ply_cap"] and len(game["roots"]) == game["plies"],
                "invalid EG game end")
        for ply, root in enumerate(game["roots"]):
            tier = root["tier"]
            require(root["type"] == "root" and root["ply"] == ply and root["actor"] in range(4)
                    and root["mover"] == 1 and root["correct"] in (-1, 0, 1)
                    and len(root["old"]) == 2 and all(0 <= node < 129 for node in root["old"])
                    and tier in (-1, 0, *LEVELS), "invalid EG root")
            if tier in LEVELS:
                lo, hi = ((2, 3), (4, 5), (6, 8))[tier-1]
                require(lo <= root["distance"] <= hi and root["nodes"] > 0 and root["pieces"] > 6,
                        "EG proof distance does not match tier")
    gates["eg_blocks"] = bool(blocks) and blocks[-1]["games"] == len(games) and all(
        0 < block["seconds"] <= cfg["max_block_seconds"] for block in blocks)
    results = eg.summary(games, cfg["ladder_positions"])["full"]
    for tier in LEVELS:
        gates[f"eg_level_{tier}_count"] = results["levels"][tier]["positions"] >= cfg["ladder_positions"]
    return dict(results, seconds=sum(block["seconds"] for block in blocks))


NAMES = {"type/capture": "明子接触", "type/quiet": "静着", "type/flag": "旗相关", "type/defense": "防守静步"}


def html_table(headers, rows):
    head = "".join(f"<th>{escape(label)}</th>" for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def loss(row):
    return f"{mr_verify.number(row['loss'])} {mr_verify.interval(row)}"


def ledger(scan):
    ideas = {"type/capture": "配对检查明子交战净收益与下一席回吃",
             "type/quiet": "按应着席检查静步让出的威胁与旗路",
             "type/flag": "按夺旗和旗前推进分层补样",
             "type/defense": "单列挡住直接旗威胁后的风险"}
    main = scan["v3-native"]
    alternate = scan["heuristic-3-all"]
    gates = mr_verify.precision_gates(scan)
    rows = []
    for index, tag in enumerate(main["types"][:3], 1):
        row, other = main["tags"][tag], alternate["tags"][tag]
        share = "／".join(mr_verify.percent(cell["share"]) + "%" for cell in (row, other))
        ready = all(gates[f"v3-native/{tag}/{check}"] for check in ("precision", "count"))
        rows.append((f"V3M 候选 {index}", f"{NAMES[tag]}，{row['n']} 根", f"V3M 扣分占比 {share}",
                     f"{loss(row)}／{loss(other)} pp", ideas[tag], "未测", "待配对验证" if ready else "待补样"))
    return html_table(("编号", "局面与问题", "来源", "损失（每次出现）", "改动", "改后（每次出现）", "状态"), rows)


def receipt_tables(scan, eg_summary):
    grades = [(policy, *lineup["grades"].values(), lineup["unknown"]) for policy, lineup in scan.items()]
    types = []
    for policy, lineup in scan.items():
        for tag in lineup["types"]:
            row = lineup["tags"][tag]
            checks = [f"{row['checks'][key][0]} / {row['checks'][key][1]}" for key in CHECKS]
            types.append((policy, NAMES[tag], row["n"], row["mistakes"], mr_verify.percent(row["mistake_rate"]) + "%",
                          loss(row), mr_verify.percent(row["share"]) + "%", *checks))
    levels = []
    for tier, distance in zip(LEVELS, ("2～3", "4～5", "6～8"), strict=True):
        row = eg_summary["levels"][tier]
        interval = "未估" if row["before_ci"] is None else "～".join(
            f"{rate:.2%}" for rate in row["before_ci"])
        costs = "／".join(mr_verify.number(row[f"p{percentile}_ms"]) for percentile in (50, 99))
        levels.append((f"{tier}（{distance}）", f"{row['before']}／{row['positions']}", interval,
                       f"{row['found']}／{eg_summary['roots']}", costs, f"{row['unresolved']}／{row['attempts']}"))
    return "\n\n".join((
        html_table(("续局阵容", "好着", "缓着", "疑问手", "败着", "未决"), grades),
        html_table(("续局阵容", "类型", "根数", "失误", "失误率", "均扣 pp（95% 区间）", "总扣分占比",
                    "一手胜", "走后风险", "强制胜"), types),
        html_table(("级别（裁判手）", "改前正确／题数", "95% Wilson 区间", "发现／全明根", "求解 P50／P99 ms",
                    "该深度未决／尝试"), levels),
        ledger(scan),
    )) + "\n"


def integration(gates, tables):
    full, fast = [WORK / f"check-{kind}.log" for kind in ("full", "fast")]
    golden = (ROOT / "tests/golden_seed42.sha256").read_text(encoding="utf-8").strip()
    for log in (full, fast):
        gates[log.stem] = log.is_file() and "CHECK PASS elapsed_seconds=" in log.read_text(encoding="utf-8-sig")
    full_text = full.read_text(encoding="utf-8-sig") if full.is_file() else ""
    gates["golden_and_c1"] = (f"golden_seed42_sha256={golden}" in full_text
                              and "PASS C1 decision audits byte-identical" in full_text)
    gates["receipt_tables"] = RECEIPT.is_file() and tables in RECEIPT.read_text(encoding="utf-8")
    for flag, path in (("receipt", RECEIPT), ("log", full), ("log", fast)):
        gates[f"lint/{path.name}"] = path.is_file() and subprocess.run(
            [sys.executable, ROOT / "tools/agent_lint.py", f"--{flag}", path], cwd=ROOT).returncode == 0
    gates["scope"] = subprocess.run([sys.executable, ROOT / "tools/check_scope.py", "--ticket",
                                     "v3m-full-error-map"], cwd=ROOT).returncode == 0


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write recomputed tables for the receipt")
    args = parser.parse_args()
    cfg = settings()
    gates = {}
    result = error_map(cfg, gates)
    eg_summary = ladder(cfg, gates)
    tables = receipt_tables(result["scan"], eg_summary)
    details = "# 四席全明 v3-native 失误地图\n\n" + mr_verify.table("小试", result["pilot"]) + "\n" + (
        mr_verify.table("正式扫描", result["scan"]))
    evidence = [*mr.WORK.glob("*/*.jsonl"), *mr.WORK.glob("*/*.json"), *eg.WORK.glob("*.jsonl"),
                *WORK.glob("pre-header-fix.json"),
                eg.WORK / "inputs.json", mr.WORK / "projection.json"]
    result.update(ladder=eg_summary, gates=gates,
                  hashes={path.relative_to(WORK).as_posix(): mr.digest(path) for path in sorted(evidence)})
    expected = {"receipt-tables.md": tables, "map.md": details}
    if args.write:
        for name, value in expected.items():
            (WORK / name).write_text(value, encoding="utf-8")
        eg.atomic(WORK / "summary.json", result)
    else:
        for name, value in expected.items():
            path = WORK / name
            gates[name] = path.is_file() and path.read_text(encoding="utf-8") == value
        # Compare the numerical tables and provenance independently of log gates.
        recorded = mr.read(WORK / "summary.json")
        gates["summary"] = all(recorded[key] == value for key, value in result.items() if key != "gates")
        integration(gates, tables)
    print(json.dumps(gates, sort_keys=True))
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise SystemExit(str(error)) from None

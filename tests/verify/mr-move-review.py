"""Recompute all MR tables and exhibit every missing or failed evidence gate."""

from argparse import ArgumentParser
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mr"))
from run import WORK, digest, inputs, read, rows, sample, settings
from stats import CHECKS, project, summarize


def load(stage, cfg, n, k):
    directory = WORK / stage
    manifest = read(directory / "inputs.json")
    games, roots, blocks = [rows(directory / name) for name in ("games.jsonl", "roots.jsonl", "blocks.jsonl")]
    start = cfg[f"{stage}_first_seed"]
    seeds = list(range(start,start + cfg[f"{stage}_layouts"]))
    rng = cfg["sample_seed"] + start
    if manifest != inputs(cfg,stage,k,n,seeds,rng):
        raise ValueError(f"{stage} input fingerprints or parameters differ")
    expected = {row["seed"]: row for row in games}
    if len(expected) != len(games) or set(expected) - set(seeds):
        raise ValueError(f"{stage} unexpected/duplicate opening")
    if any(not 1 <= row["plies"] <= cfg["ply_cap"] or row["result"] not in range(4) for row in games):
        raise ValueError(f"{stage} invalid game result")
    ids = {(row["seed"], row["ply"]) for row in roots}
    complete_games = len(games) == len(seeds)
    planned = set(sample([expected[seed] for seed in seeds], n, rng)) if complete_games else set()
    if len(ids) != len(roots) or ids - planned:
        raise ValueError(f"{stage} unexpected/duplicate review root")
    if any(row["layout"] != expected[row["seed"]]["layout"] for row in roots):
        raise ValueError(f"{stage} layout identity drift")
    seconds = sum(row["seconds"] for row in blocks)
    gates = {f"{stage}_complete": complete_games and ids == planned,
             f"{stage}_time": bool(blocks) and 0 < seconds <= cfg[f"{stage}_seconds"]
             and all(0 < row["seconds"] <= cfg["max_block_seconds"] for row in blocks)}
    return games, roots, seconds, gates


def number(value):
    return "未估" if value is None else f"{value:.2f}"


def percent(value):
    return number(None if value is None else 100 * value)


def interval(row):
    w = row["half_width"]
    if w is None:
        return "未估"
    avg = row["loss"]
    return f"[{avg-w:.2f}, {avg+w:.2f}]"


def table(stage, report):
    result = [f"## {stage}", ""]
    for name, lineup in report.items():
        result += [f"### {name}", "",
                   "| 好着 | 缓着 | 疑问手 | 败着 | 无可用确认对 |",
                   "|---:|---:|---:|---:|---:|",
                   "| " + " | ".join(map(str, [*lineup["grades"].values(), lineup["unknown"]])) + " |",
                   "", "静评候选 0～4 的截断数 " + ", ".join(map(str, lineup["screen_truncated_by_candidate"])),
                   "独立确认的原着／备选截断数 " + " / ".join(map(str,lineup["refit_truncated"])),
                   "", "| 标签 | 根 | 已估 | 布局 | 失误 | 失误率 % | 均扣 pp | 95% 区间 pp |"
                   " 截断界 pp | 续局噪声 pp | 总扣分占比 % | 一手证胜 | 走后风险 | 强制胜 |",
                   "|" + "---|" * 14]
        order = ["overall", *lineup["types"], *(tag for tag in lineup["tags"] if tag not in lineup["types"])]
        for tag in order:
            row = lineup["overall"] if tag == "overall" else lineup["tags"][tag]
            lo, hi = row["trunc_bounds"]
            checks = [f"{row['checks'][item][0]} / {row['checks'][item][1]}" for item in CHECKS]
            fields = [tag, row["n"], row["known"], row["layouts"], row["mistakes"], percent(row["mistake_rate"]),
                      number(row["loss"]), interval(row), f"[{lo:.2f}, {hi:.2f}]",
                      number(row["repeat_noise"]), percent(row["share"]), *checks]
            result.append("| " + " | ".join(map(str,fields)) + " |")
        result.append("")
    return "\n".join(result)


def precision_gates(report):
    gates = {}
    for name, lineup in report.items():
        top = lineup["types"][:3]
        gates[f"{name}/three_types"] = len(top) == 3
        for tag in top:
            row = lineup["tags"][tag]
            width = row["half_width"]
            truncation = max(abs(value - row["loss"]) for value in row["trunc_bounds"]) if width is not None else 100
            gates[f"{name}/{tag}/precision"] = width is not None and width + truncation <= 2
            gates[f"{name}/{tag}/count"] = row["mistakes"] >= 100
    return gates


def report_markdown(pilot, scan):
    method = (
        "# 四席全明 T1 失误地图\n\n"
        "两种续局阵容各占四席，使用同批 T1 自对弈根。每根以原着对比静评分前四个其他合法着，"
        "按配对差筛选后用独立试次确认。胜、和、负计 100、50、0 分，截断保留为未知。\n\n"
        "好着 ≤1pp，缓着 (1,5]pp，疑问手 (5,15]pp，败着 >15pp。失误率使用有确认配对的根，"
        "均扣分保留有符号的差，扣分占比按正差之和计算。95% 区间以初始布局聚类，截断界展示缺失配对允许的范围。"
        "续局噪声为根内均值标准误的均方根。三项检查的单元格写拦截数 / 未决数，分母为该标签下的失误数。\n\n"
        "旗相关为夺旗或静步落在敌旗邻边，其次归类明子接触、防住己旗直接威胁的静步、其他静着。"
        "应着按原着确认支在首轮内引起退席或终局的首手投票。风险检查只判断紧接一步可被判团队负，"
        "强制胜只报告指定视界内的证明，节点预算耗尽保留未决。\n\n"
    )
    return method + table("小试",pilot) + "\n" + table("正式扫描",scan)


def verify(cfg, args):
    pilot_k = cfg["pilot_k"]
    games, roots, seconds, gates = load("pilot",cfg,cfg["pilot_roots"],pilot_k)
    pilot = summarize(roots,cfg,pilot_k)
    if not all(gates.values()):
        return dict(passed=False, gates=gates, pilot=pilot)
    cap = cfg["scan_layouts"] * min(row["plies"] for row in games)
    plan = project(roots,cfg,seconds,cap)
    projection = WORK / "projection.json"
    if args.project:
        projection.write_text(json.dumps(plan,indent=2) + "\n",encoding="utf-8")
        return dict(passed=True, gates=gates, projection=plan, pilot=pilot)
    if read(projection) != plan:
        raise ValueError("scan projection does not match pilot")
    scan_games, scan_roots, scan_seconds, scan_gates = load("scan",cfg,plan["n"],plan["k"])
    gates.update(scan_gates)
    gates["independent_panels"] = not ({row["layout"] for row in games} & {row["layout"] for row in scan_games})
    scan = summarize(scan_roots,cfg,plan["k"])
    gates.update(precision_gates(scan))
    report = report_markdown(pilot, scan)
    path = WORK / "map.md"
    if args.write:
        path.write_text(report,encoding="utf-8")
    gates["tables"] = path.is_file() and path.read_text(encoding="utf-8") == report
    hashes = {f"{stage}/{name}": digest(WORK / stage / name) for stage in ("pilot","scan")
              for name in ("inputs.json","games.jsonl","roots.jsonl","blocks.jsonl")
              if (WORK / stage / name).is_file()}
    return dict(passed=all(gates.values()), gates=gates, projection=plan, pilot=pilot, scan=scan,
                seconds={"pilot": seconds, "scan": scan_seconds}, hashes=hashes)


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--project", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    try:
        result = verify(settings(),args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        result = dict(passed=False, gates={"evidence": False}, error=str(error))
    if args.write:
        (WORK / "summary.json").write_text(json.dumps(result,indent=2) + "\n",encoding="utf-8")
    compact = {key: value for key, value in result.items() if key not in ("pilot", "scan")}
    compact["grades"] = {stage: {name: row["grades"] for name, row in result.get(stage, {}).items()}
                         for stage in ("pilot", "scan")}
    print(json.dumps(compact,sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

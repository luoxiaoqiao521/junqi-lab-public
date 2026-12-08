"""Render aggregate D1 evidence as Markdown once all six sources are available."""
from collections import defaultdict
import json
import sys

from arena import ARMS, WORK
from run import REASONS, merge_counts

SOURCES = [*ARMS, "panel", "human"]
PHASES = ["1–80", "81–180", "181+", "末段"]
LABELS = ["错失可证胜", "领先方摇摆", "结构僵局", "弱方合理求和", "均势互守", "其他", "截断"]


def percent(numerator, denominator):
    if not denominator:
        return "—"
    return f"{numerator}/{denominator} ({numerator/denominator:.1%})"


def table(headers, rows):
    row = lambda values: "| " + " | ".join(map(str, values)) + " |"
    return "\n".join([row(headers), row(["---"]*len(headers)), *map(row, rows)])


def summaries(depth):
    return {source: json.loads((WORK / f"{source}-depth{depth}-summary.jsonl").read_bytes())
            for source in SOURCES}


def distributions(results):
    return table(["来源", "总局", "和局", *LABELS], [
        [source, sum(r["outcomes"].values()), r["outcomes"].get("3", 0),
         *(r["reasons"].get(reason, 0) for reason in REASONS)] for source, r in results.items()
    ])


def tactical(results):
    return table(["来源", "采样点", "预算耗尽", "达目标深度", "胜证", "有通路", "访问节点"], [
        [source, count, percent(exhausted, count), percent(complete, count), wins, route, nodes]
        for source, (count, exhausted, wins, route, complete, nodes)
        in ((source, r["probes"]) for source, r in results.items())
    ])


def stages(results):
    rates, posture = [], []
    for source, summary in results.items():
        stages = defaultdict(lambda: [0]*15)
        for item in summary["measures"]:
            policy, _, phase, form, counts = ["human", *item] if source == "human" else item
            merge_counts(stages[policy, phase, form], counts)
        for (policy, phase, form), values in sorted(stages.items()):
            plies, purposeless, repeat, referee, swings, escapes, longest, *_ = values
            if form == 2:
                rates.append([source, policy, PHASES[phase], percent(purposeless, plies), longest,
                              percent(repeat, plies), percent(referee, plies),
                              percent(swings, plies), percent(escapes, plies)])
        for policy in sorted({key[0] for key in stages}):
            posture.append([source, policy, *(percent(stages[policy, 3, form][4],
                                     stages[policy, 3, form][0]) for form in (1, 0, -1))])
    return [table(["来源", "棋手", "阶段", "无目的", "最长本席连续段", "公开重复",
                   "裁判重复", "摇摆", "逃跑"], rates),
            table(["来源", "棋手", "末段领先", "末段均势", "末段落后"], posture)]


def render():
    primary = summaries(6)
    need_secondary = any(r["probes"][1]*2 > r["probes"][0] for r in primary.values())
    parts = ["# D1 和局调查分表", "## 深 6 主口径", distributions(primary), tactical(primary),
             "已证胜可以在达到目标深度前停止。超预算零值为未决。"
             "结构僵局的通路证据只涵盖采样点，并按固定障碍判定。"]
    if need_secondary:
        secondary = summaries(4)
        parts.extend(["## 深 4 副口径", distributions(secondary), tactical(secondary)])
    parts.extend(["## 逐阶段目的与重复", *stages(primary)])
    human = primary["human"]
    parts.append(f"档案静步钟达到配置边界 {human['static_draws']}/{human['games']} 局。"
                 "档案观察按封存回放配置计算。")
    parts.append("## R2b 候选替换分")
    parts.append(table(["来源", "有静步候选的重复着", "分差 0", "分差 ≤3", "分差 >3"], [
        [source, sum(r["margins"].values()), r["margins"].get("0", 0),
         sum(count for gap, count in r["margins"].items() if int(gap)<=3),
         sum(count for gap, count in r["margins"].items() if int(gap)>3)]
        for source, r in primary.items() if source in ("t1-prior", "t1-none", "mixed")
    ]))
    parts.append("替换分按原生 T1 得分单位计，限走前领先或均势、有非重复静步候选的重复着；"
                 "结果仅用于设置 R2b 的起始参数。")
    return "\n\n".join(parts)+"\n"


if __name__ == "__main__":
    output = render()
    if len(sys.argv) == 2:
        with (WORK / sys.argv[1]).open("x", encoding="utf8") as path:
            path.write(output)
    else:
        print(output, end="")

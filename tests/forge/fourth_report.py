"""Compact evidence for the controller and a local, identifier-only explorer handoff."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import random
import time
from diagnostics import diagnose
from flag_loss import CLASSES
from fourth import (CHAMP, NAMES, OUT, C, P, R, OLD, F, START, STRICT, DIAG, PLAN, EVIDENCE, SENTINELS, BASE,
                    GATES, TRAIN, FIT, SUMMARY, done, entrants, rows, one, append, digest)
from third_report import LOSSES, FACTS, LADDER, NEXT, findings, pairs, statistics, signed
from cycle_data import batch_size

ANALYSIS = OUT/"analysis.jsonl"


def examples(entries):
    order = dict(proved=0,line=1,none=2,unknown=3)
    ranked = sorted(entries,key=lambda item:(order[item[1]["status"]],item[1]["earlier_unknown"],item[0]["seed"]))
    return [f"{r['seed']}/A{r['a_team']}/{x['first']}/{x['capture']}" for r,x in ranked[:3]]


def distribution(entries,field):
    counts = Counter(x["capture"]-x[field] for r,x in entries if x[field]>=0)
    return [counts[i] for i in range(1,F["defence_plies"]+1)]


def diagnosis():
    data = list(rows(EVIDENCE))
    all_entries = [(r,x) for r in data for x in r["flags"]]
    groups = {}
    for name in CLASSES:
        items = [(r,x) for r,x in all_entries if x["class"]==name]
        proved = [(r,x) for r,x in items if x["status"]=="proved"]
        statuses = Counter(x["status"] for r,x in items)
        groups[name] = dict(count=len(items),games=len({r["event"] for r,x in items}),statuses=statuses,
                            decisive=sum(x["decisive"]>=0 for r,x in items),
                            uncertain_first=sum(x["earlier_unknown"] for r,x in proved),
                            distribution=distribution(proved,"first"),references=examples(items))
    return dict(groups=groups,games=len(data),with_flags=sum(bool(r["flags"]) for r in data),events=len(all_entries),
                by_cycle=Counter(str(r["cycle"]) for r,x in all_entries),strict=distribution(all_entries,"decisive"),
                proof=distribution([(r,x) for r,x in all_entries if x["status"]=="proved"],"first"),
                line=distribution([(r,x) for r,x in all_entries if x["status"]=="line"],"first"),
                sources=[digest(f) for f in (STRICT,DIAG,PLAN,EVIDENCE)])


def sample():
    games = [g for r in done().values() for pair in pairs(r) for g in pair["games"] if g["a_score"]==1]
    chosen = random.Random(P["judge_seed"]).sample(games,min(P["judge_games"],len(games)))
    start = sum(1 for _ in rows(LOSSES))
    with ThreadPoolExecutor(P["judge_games"]) as pool:
        for i,r in enumerate(pool.map(diagnose,chosen[start:]),start):
            append(LOSSES,[dict(r,seed=r["deal"],event=i)])


def statistics4(trial):
    row = statistics(trial)
    row["truncated"] = sum(g["result"]==4 for p in pairs(trial) for g in p["games"])
    return row


def forecast(series):
    n = sum(r["pairs"] for r in series.values())
    seconds = sum(r["seconds"] for r in series.values())
    return dict(k=batch_size(seconds/n,n/len(series)),mean=n/len(series),pair_seconds=seconds/n) if n else dict(k=0)


def page(row):
    if row["cycle_verdict"]=="invalid":
        return "# FG 4 · invalid\n\n哨兵或时限检查未过，冠军仍为 v51pack。\n"
    lines = ["# FG 4 · "+row["cycle_verdict"],"",
             f"冠军 {CHAMP}，200 根平均深度 {row['depth']:.3f}，每秒 {row['nps']:,.0f} 节点。",
             f"沿用循环 3 的倍节点曲线，10k→20k {signed(row['curve']['lower'])}，20k→40k {signed(row['curve']['upper'])} Elo。",
             "","## 快筛决定","","所有 S 估计都受早停影响，未经确认。"]
    for gate in row["gates"]:
        name = gate["name"]
        trial = row["trials"].get(name)
        if not trial:
            lines.append(f"- {name} 未进台，{gate['reason']}，Elo 未测。")
            continue
        result = {1:"到达上界，待 C 确认",-1:"到达下界，拒绝",0:"达到上限，不定"}[trial["decision"]]
        lines.append(f"- {name} {trial['pairs']} 副，{signed(trial['elo'])} Elo，{result}。")
    lines.extend(["","## 失旗事件","","标识为发牌/A队/可防手/夺旗手，手数从零起，−1 表示未找到。"
                  "只把对所有合法回复都成立的防守计入已证。其余可防手仅用于复盘实战路线。",""])
    groups = row["diagnosis"]["groups"]
    for k in sorted(groups,key=lambda k:-groups[k]["count"]):
        g = groups[k]
        lines.append(f"- {k} {g['count']} 次，已证 {g['statuses'].get('proved',0)}。"+"、".join(g["references"]))
    lines.extend(["","## 本轮冠军败局的双深度失分","","标识为发牌/A队/手数/局面哈希。"])
    for r in row["problems"]:
        lines.append(f"- {r['tag']} {r['count']} 次，累计 {r['total']:.2f}。"+"、".join(r["examples"]))
    if not row["problems"]:
        lines.append("抽判中未发现。")
    return "\n".join(lines)+"\n"


def publish(row):
    tmp = FACTS.with_suffix(".tmp")
    tmp.write_text(page(row),encoding="utf8")
    tmp.replace(FACTS)
    append(SUMMARY,[dict(row,facts=digest(FACTS))])


def invalid(reason):
    publish(dict(seed=F["candidate_seed"],event=0,champion=CHAMP,cycle_verdict="invalid",
                 elapsed=time.monotonic()-one(START)["start"],reason=reason))


def finish():
    sample()
    trials = done()
    if list(trials)!=entrants():
        raise ValueError("incomplete screens")
    prior = one(OLD/"cycles.jsonl")
    base = one(BASE)
    nominated = [r for r in trials.values() if r["decision"]==1]
    if not LADDER.exists():
        previous = list(rows(OLD/"ladder.jsonl"))[-1]
        append(LADDER,[dict(event=0,seed=R["panel_seed"],champion=CHAMP,parent=None,
                            source=digest(OLD/"ladder.jsonl"),elo_chain=previous["elo_chain"])])
    analysis = {k:statistics4(r) for k,r in trials.items()}
    report = dict(event=0,seed=F["candidate_seed"],cycle_verdict="productive" if nominated else "empty",
                  champion=CHAMP,nps=base["nps"],depth=base["depth"],curve=prior["curve"],
                  gates=list(rows(GATES)),diagnosis=diagnosis(),checks=one(SENTINELS)["checks"],analysis=analysis,
                  trials=trials,problems=findings(),outcome=digest(FIT),forecast=forecast(trials),
                  ladder=digest(LADDER),elapsed=time.monotonic()-one(START)["start"])
    if report["elapsed"]>=3600:
        invalid("timeout")
        return
    if not ANALYSIS.exists():
        append(ANALYSIS,[report])
    publish(report)
    for i,r in enumerate(nominated):
        seed = r["seed"]+C["S"]["cap"]
        append(NEXT,[dict(event=i,seed=seed,name=r["name"],champion=CHAMP,stage="C",source=digest(SUMMARY),
                          next_seed=seed,llr=0,scores=[],pairs=0,model=one(FIT)["model"] if r["name"]=="G7" else None)])
    print("cycle",report["cycle_verdict"],round(report["elapsed"],1),report["forecast"],flush=True)

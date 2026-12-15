"""Cycle-three evidence, ordered-pair summaries, and an aggregate-only explorer page."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import math
import random
import time
from diagnostics import diagnose
from measure import bins
from packet import interval
from third import (C, P, R, T, N, OLD, OUT, HOME, SUMMARY, PROFILE, START, GATES, PROBE, REFERENCE,
                   LOW, UPPER, FIT, PACK, TRIALS, SENTINELS, one, rows, digest, append, current, parent,
                   champion, done)

LOSSES = OUT/"losses.jsonl"
FACTS = HOME/"facts.md"
LADDER = OUT/"ladder.jsonl"
NEXT = OUT/"confirmation.jsonl"


def pairs(trial):
    return rows(OUT/f"matches-{trial['name']}-{trial['stage']}.jsonl")


def statistics(trial):
    scores = one(UPPER)["scores"] if trial["name"]=="double" else []
    trace = [[len(scores),trial_prior()]] if scores else []
    results,ends = Counter(),Counter()
    triggers,plies,depth = 0,0,0
    for pair in pairs(trial):
        scores.extend(bins(pair["games"]))
        if pair["pairs"]%10==0 or pair["pairs"]==trial["pairs"]:
            trace.append([pair["pairs"],pair["llr"]])
        for g in pair["games"]:
            results[g["a_score"]]+=1
            if g["a_score"]>=.5:
                tag = g["turns"][-1]["hindsight"]["tag"]
                kind = "loss" if g["a_score"]==1 else "draw"
                phase = sum(g["plies"]>=v for v in P["phase_ends"])
                reason = "flag" if tag in ("bomb_flag","flag_taken") else "exhausted"
                if g["end"]!=1:
                    reason = "quiet71" if g["end"]==2 else "other"
                ends[f"{kind}-{reason}-{phase}"]+=1
            for t in g["turns"]:
                d = t["decision"]
                if d["seat"]%2==g["a_team"]:
                    plies+=1
                    depth+=d["depth"]
                    triggers+=d["triggers"]
    wdl = [results[1],results[.5],results[0]]
    if trial["prior"]:
        from round_panel import BEFORE
        prior = one(BEFORE/"results.jsonl")["double"]
        if prior["pairs"]!=trial["prior"]:
            raise ValueError("bad WDL prefix")
        wdl = [x+y for x,y in zip(wdl,prior["wdl"],strict=True)]
    return dict(wdl=wdl,trace=trace,interval=interval(scores),score=sum(scores)/(4*len(scores)),endings=ends,
                triggers=triggers,plies=plies,depth=depth/plies,stop={1:"H1",-1:"H0",0:"cap"}[trial["decision"]])


def trial_prior():
    from round_panel import BEFORE
    return one(BEFORE/"results.jsonl")["double"]["llr"]


def sample():
    # Draw only from losses by the final champion at its normal 20k budget.
    trials = done()
    rng = random.Random(P["judge_seed"])
    chosen = []
    for arm in ("G9","double"):
        if arm not in trials or len(chosen)==P["judge_games"]:
            continue
        eligible = [g for pair in pairs(trials[arm]) for g in pair["games"]
                    if g["B"]==champion() and g["nodes_b"]==N and g["a_score"]==1]
        chosen.extend(rng.sample(eligible,min(len(eligible),P["judge_games"]-len(chosen))))
    prior = list(rows(LOSSES))
    with ThreadPoolExecutor(P["judge_games"]) as pool:
        for i,g in enumerate(pool.map(diagnose,chosen[len(prior):]),len(prior)):
            append(LOSSES,[dict(g,event=i,seed=g["deal"])])


def findings():
    groups = defaultdict(list)
    for g in rows(LOSSES):
        for t in g["turns"]:
            f = t["decision"]["judge"]
            if f["strict"] and f["team"]!=g["a_team"]:
                ref = f"{g['deal']}/A{g['a_team']}/{t['ply']}/{f['position']}"
                groups[t["hindsight"]["tag"]].append((f["loss"],ref))
    ranking = [dict(tag=k,count=len(v),total=sum(loss for loss,_ in v),
                    examples=[ref for _,ref in sorted(v,reverse=True)[:3]]) for k,v in groups.items()]
    return sorted(ranking,key=lambda r:-r["total"])


def curve():
    upper = done()["double"]
    lower = one(LOW)
    def convert(ratio):
        if not .5<=ratio<=2:
            return None
        slope = upper["elo"] if ratio>=1 else lower["elo"]
        return None if slope is None else slope*math.log2(ratio)
    ratio = one(PROBE)["nps"]/one(REFERENCE)["nps"]
    cost = convert(ratio)
    confirmation = done()["G6"]["elo"]
    return dict(lower=lower["elo"],upper=upper["elo"],g6_ratio=ratio,
                adjusted=None if cost is None or confirmation is None else confirmation+cost,
                pack_elo=convert(one(PACK)["ratio"]) if one(PACK)["passed"] else None)


def ladder():
    previous = list(rows(OLD/"ladder.jsonl"))[-1]
    entries = [dict(event=0,seed=T["confirm_seed"],champion="v51",parent=None,
                    source=digest(OLD/"ladder.jsonl"),elo_chain=previous["elo_chain"])]
    if parent()=="v52":
        entries.append(dict(event=1,seed=T["confirm_seed"],champion=parent(),parent="v51",path="C",
                            source=done()["G6"]["source"],elo_chain=entries[-1]["elo_chain"]+[done()["G6"]["elo"]]))
    if one(PACK)["promote"]:
        entries.append(dict(event=len(entries),seed=R["panel_seed"],champion=champion(),parent=parent(),
                            path="equivalence",estimated=True,source=digest(PACK),
                            elo_chain=entries[-1]["elo_chain"]+[curve()["pack_elo"]]))
    return entries


def signed(v):
    return "n/a" if v is None else f"{v:+.1f}"


def page(summary):
    if summary["cycle_verdict"]=="invalid":
        return "# FG 3 · invalid\n\n本轮作废，冠军仍为 V5.1。\n"
    slopes = summary["curve"]
    lines = ["# FG 3 · "+summary["cycle_verdict"],"",
             f"当前冠军 {summary['champion']}，200 根每秒 {summary['nps']:,.0f} 节点，平均完成深度 {summary['depth']:.3f}。",
             f"倍节点曲线 10k→20k {signed(slopes['lower'])} Elo，20k→40k {signed(slopes['upper'])} Elo。"
             f"上段 {summary['analysis']['double']['stop']}，{summary['trials']['double']['pairs']} 副。",
             "热点 "+ "、".join(f"{k} {v:.2%}" for k,v in summary["hot"].items())+"。","",
             "## 候选与决定",""]
    for name in ("G6","G6-time","G9"):
        r = summary["trials"].get(name)
        if not r:
            lines.append(f"- {name} 未进台，原因 {summary['gate']['reason']}，Elo 未测。")
            continue
        outcome = summary["analysis"][name]["stop"]
        reason = {"H0":"到达拒绝界","H1":"到达接受界","cap":"到达上限，未定"}[outcome]
        if name=="G6":
            reason+="，"+("晋升 V5.2" if outcome=="H1" else "未晋升")
        elif name=="G6-time":
            reason+="，同时间独立对照"
        elif outcome=="H1":
            reason+="，待 C 确认"
        lines.append(f"- {name} {r['stage']} {r['pairs']} 副，{signed(r['elo'])} Elo，{reason}。")
    pack = summary["pack"]
    reason = "等价且提速，晋升" if pack["promote"] else "未提速" if pack["passed"] else "等价检查失败"
    lines.append(f"- G1＋吃子生成＋叶估值，{reason}，对比 {pack['checked']:,} 次叶值，折算 {signed(slopes['pack_elo'])} Elo。")
    lines += ["","## 冠军败局的双深度失分","",
              "按累计损失排序。标识依次为发牌、A 队、从零起算的手数、局面哈希。回放索引 rv2-hour3/losses.jsonl。",""]
    for r in summary["problems"]:
        lines.append(f"- {r['tag']} 共 {r['count']} 次，累计 {r['total']:.2f}。"+ "、".join(r["examples"]))
    if not summary["problems"]:
        lines.append("样本未发现双深度失分。")
    return "\n".join(lines)+"\n"


def publish(report):
    text = page(report)
    tmp = FACTS.with_suffix(".tmp")
    tmp.write_text(text,encoding="utf8")
    tmp.replace(FACTS)
    append(SUMMARY,[dict(report,facts=digest(FACTS))])


def invalid(reason):
    publish(dict(seed=T["confirm_seed"],event=0,champion="v51",cycle_verdict="invalid",
                 elapsed=time.monotonic()-one(START)["start"],reason=reason))


def finish():
    sample()
    trials = done()
    pack = one(PACK)
    hot = one(PROFILE)
    # A candidate's S or C acceptance counts. The doubling control cannot produce a candidate.
    productive = any(r["decision"]==1 for name,r in trials.items() if name!="double")
    analysis = {k:statistics(r) for k,r in trials.items()}
    if not LADDER.exists():
        append(LADDER,ladder())
    report = dict(seed=T["confirm_seed"],event=0,cycle_verdict="productive" if productive else "empty",
                  champion=champion(),nps=current()["nps"],depth=current()["depth"],slots=R["slots"],
                  curve=curve(),pack={k:pack.get(k) for k in ("passed","promote","ratio","checked","mismatch")},
                  hot={k:hot["shares"][k] for k in hot["hot"]},gate=one(GATES),problems=findings(),
                  trials=trials,analysis=analysis,ladder=digest(LADDER),policy=digest(FIT),
                  checks=one(SENTINELS)["checks"],elapsed=time.monotonic()-one(START)["start"])
    if report["elapsed"]>=3600:
        invalid("timeout")
        raise TimeoutError("third cycle exceeded ceiling")
    publish(report)
    if trials.get("G9",{}).get("decision")==1:
        seed = T["policy_seed"]+C["S"]["cap"]
        append(NEXT,[dict(seed=seed,event=0,name="G9",champion=champion(),model=one(FIT)["model"],
                          stage="C",next_seed=seed,pairs=0,scores=[],llr=0,source=digest(SUMMARY))])
    print("cycle",report["cycle_verdict"],report["champion"],round(report["elapsed"],1),report["curve"],flush=True)

"""Recompute IB pilot statistics and the variance/time projection."""

from collections import Counter
from math import floor, sqrt
from pathlib import Path
from statistics import mean, variance
import sys

from run import ROOT, fingerprints

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vf"))
from estimate import interval, outcome, scores


def paired(old, new, actor, transitions, shared=False):
    def terminal(end):
        result, plies, reason = end
        return dict(result=result, plies=plies, end_reason=reason)

    before, after = terminal(old), terminal(new)
    transitions[f"{outcome(before, actor)}->{outcome(after, actor)}"] += 1
    old_lo, old_hi = scores(before, actor)
    new_lo, new_hi = scores(after, actor)
    return (0, 0) if shared else (new_lo-old_hi, new_hi-old_lo)


def measures(blocks, cfg):
    groups = [(sum(mean(p[0] for p in root) for root in block),
               sum(mean(p[1] for p in root) for root in block), len(block)) for block in blocks]
    points = sum(n for _, _, n in groups)
    lo = 100*sum(a for a, _, _ in groups)/points
    hi = 100*sum(b for _, b, _ in groups)/points
    estimate = (lo+hi)/2
    means = [[100*mean((a+b)/2 for a, b in root) for root in block] for block in blocks]
    residuals = [sum(block)-len(block)*estimate for block in means]
    per_layout = mean(map(len, means))
    within = mean(variance([100*(a+b)/2 for a, b in root]) if len(root)>1 else 0
                  for block in blocks for root in block)
    k = len(next(root for block in blocks for root in block))
    noise_component = within/per_layout
    cluster_var = max(0.0, variance(residuals)/per_layout**2 - noise_component/k)
    return dict(points=points, layouts=sum(bool(b) for b in blocks), k=k,
                estimate_pp=estimate, identified_pp=[lo, hi],
                ci_pp=interval(groups, cfg["bootstrap_draws"], cfg["bootstrap_seed"]),
                pair_noise_sd_pp=sqrt(within), layout_var_pp2=cluster_var,
                pair_noise_component_pp2=noise_component)


def divergences(games, field, lineup, cfg):
    blocks, transitions = [], Counter()
    for game in games:
        pairs = []
        for root in game["roots"]:
            if not root[field] or root["old"]==root["next"]:
                continue
            legs = ([(game["end"], root["native"])] if lineup=="native" else root["heuristic"])
            pairs.append([paired(old, new, root["actor"], transitions) for old, new in legs])
        blocks.append(pairs)
    return dict(measures(blocks, cfg), transitions=dict(transitions))


def validate(games, cfg, stage):
    expected = fingerprints(cfg)
    first = cfg[stage]["first_seed"]
    if not games or [g["seed"] for g in games] != list(range(first, first+len(games))):
        raise ValueError(f"missing or noncontiguous IB {stage} seeds")
    if len(games)>cfg[stage]["layouts"] or len({g["layout"] for g in games})!=len(games):
        raise ValueError("IB layout count mismatch")
    for game in games:
        if (7100001 <= game["seed"] <= 7100400 or game["schema"]!="IB0001" or game["stage"]!=stage or
                game["fingerprints"]!=expected or game["seconds"]<=0):
            raise ValueError("IB provenance mismatch")
        if stage=="whole":
            assert [r["rotation"] for r in game["rotations"]] == list(range(4))
            for r in game["rotations"]:
                assert r["first"] == (game["first"]+r["rotation"])%4
                assert 0 <= r["changed"] <= r["eligible"] <= r["on"][1]
                assert r["changed"] or r["on"]==r["off"]
        else:
            for field in ("guard", "p18"):
                plies = [r["ply"] for r in game["roots"] if r[field]]
                assert plies==sorted(set(plies)) and all(0 <= p < game["end"][1] for p in plies)
            for r in game["roots"]:
                assert r["rank"] in (9, 10, 11) and r["actor"]%2==r["area"]%2
                assert r["guard"] or (r["p18"] and r["first_response"])
                if r["old"]!=r["next"]:
                    assert len(r["heuristic"])==cfg["repeats"] and r["heuristic_ns"]>0 and r["native_ns"]>0


def project(core, native, whole, games, rotations, blocks, cfg):
    nc = sum(r.get("heuristic_ns", 0) for g in games for r in g["roots"])/1e9
    elapsed = sum(g["seconds"] for g in games)
    wall = blocks["roots"]["seconds"]
    fixed = (elapsed-nc)/elapsed
    repeat = (nc/elapsed)/cfg["repeats"]
    a, b = core["layout_var_pp2"], core["pair_noise_component_pp2"]
    # Integer plan that minimizes predicted variance at the projected layout throughput.
    budget = cfg["projection_minutes"]["roots"]*60
    def layouts(k):
        return max(1, floor(budget*len(games)/(wall*(fixed+k*repeat))))
    k = min(range(1, 65), key=lambda k: (a+b/k)/layouts(k))
    nw = floor(cfg["projection_minutes"]["whole"]*60*len(rotations)/blocks["whole"]["seconds"])
    native["formal_k"] = 1
    native["formal_halfwidth_pp"] = 1.96*sqrt(native["layout_var_pp2"]/layouts(k))
    core.update(formal_k=k, formal_layouts=layouts(k),
                formal_halfwidth_pp=1.96*sqrt((a+b/k)/layouts(k)))
    whole.update(formal_layouts=nw, formal_halfwidth_pp=1.96*sqrt(whole["layout_var_pp2"]/nw))


def summarize(games, rotations, pilot_blocks, cfg):
    validate(games, cfg, "roots")
    validate(rotations, cfg, "whole")
    blocks = {b["stage"]: b for b in pilot_blocks}
    assert blocks["roots"]["layouts"]==len(games) and blocks["whole"]["layouts"]==len(rotations)
    assert 0 < sum(b["seconds"] for b in blocks.values()) <= 600
    eligible = [r for g in games for r in g["roots"] if r["guard"]]
    changes = [r for r in eligible if r["old"]!=r["next"]]
    p18 = [r for g in games for r in g["roots"] if r["p18"]]
    decisions = sum(g["end"][1] for g in games)
    split = Counter(f"{'own' if r['actor']==r['area'] else 'ally'}:"
                    f"{r['rank']}:{'first' if r['first_response'] else 'later'}" for r in changes)
    def old_move_type(root):
        if root["old_target_rank"]<0:
            return "quiet"
        return "attack_intruder" if root["old"][1]==root["next"][1] else "attack_elsewhere"

    root_stats = dict(games=len(games), decisions=decisions, eligible=len(eligible), changed=len(changes),
                      eligible_per_game=len(eligible)/len(games), changed_per_game=len(changes)/len(games),
                      eligible_share=len(eligible)/decisions, changed_share=len(changes)/decisions,
                      pick_us=sum(g["guard_ns"] for g in games)/decisions/1000,
                      old_moves=dict(Counter(map(old_move_type, changes))),
                      change_split=dict(split), p18_opportunities=len(p18),
                      p18_v3_bomb=sum(r["old_rank"]==2 and r["old"][1]==r["next"][1] for r in p18))
    h = divergences(games, "guard", "heuristic", cfg)
    v3 = divergences(games, "guard", "native", cfg)
    transitions = Counter()
    whole_blocks = [[[paired(r["off"], r["on"], 0, transitions, not r["changed"])]
                     for r in g["rotations"]] for g in rotations]
    whole_rows = [r for g in rotations for r in g["rotations"]]
    on_decisions = sum(r["on"][1] for r in whole_rows)
    on_eligible = sum(r["eligible"] for r in whole_rows)
    on_changed = sum(r["changed"] for r in whole_rows)
    whole = dict(measures(whole_blocks, cfg), transitions=dict(transitions),
                 changed_games=sum(bool(r["changed"]) for r in whole_rows),
                 on_decisions=on_decisions, eligible=on_eligible, overrides=on_changed,
                 eligible_per_game=on_eligible/len(whole_rows), changed_per_game=on_changed/len(whole_rows),
                 eligible_share=on_eligible/on_decisions, changed_share=on_changed/on_decisions)
    project(h, v3, whole, games, rotations, blocks, cfg)
    return dict(root_stats=root_stats, heuristic=h, native=v3, whole=whole,
                p18_heuristic=divergences(games, "p18", "heuristic", cfg),
                p18_native=divergences(games, "p18", "native", cfg), blocks=blocks)

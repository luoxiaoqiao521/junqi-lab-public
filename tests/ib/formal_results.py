"""Recompute the sealed IB confirmation estimands, intervals and gates."""

from collections import Counter
import json
from math import erfc, sqrt
from pathlib import Path
from random import Random
from statistics import variance
import subprocess
import sys

from analyze import interval, paired
from formal_run import EVIDENCE, ROOT, config, digest, fingerprints, read, spec_for


def lock_holds(jobs):
    common = Path(subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT, text=True).strip())
    # cpu_lock logs only the first 200 command characters. Match the ordered
    # launcher calls even if the absolute worktree path hides the spec basename.
    expected = [subprocess.list2cmdline([sys.executable, str(ROOT / "tools/run_job.py"),
                                        str(EVIDENCE / f"{job['name']}.json")])[:200] for job in jobs]
    holds = [h for h in read(common / "cpu_lock_holds.jsonl")
             if h["cwd"]==str(ROOT) and h["command"] in expected]
    assert [h["command"] for h in holds]==expected
    spent = {job["name"]: hold["seconds"] for job, hold in zip(jobs, holds)}
    assert all(0 < seconds < 1200 for seconds in spent.values()) and sum(spent.values())<=2700
    return spent, sum(spent.values())


def load(cfg, pilot):
    hashes = fingerprints(cfg)
    layouts = {g["layout"] for g in pilot}
    stages = {"roots": [], "whole": []}
    blocks = []
    for job in cfg["jobs"]:
        directory = EVIDENCE / job["name"]
        binary = directory / "block-000000.bin"
        manifest, = read(directory / "manifest.jsonl")
        checksum = digest(binary)
        assert manifest == dict(index=0, sha256=checksum)
        assert json.loads((EVIDENCE / f"{job['name']}.json").read_bytes())==spec_for(cfg, job)
        games = read(binary)
        first = job["seed"]
        assert 0 < len(games) <= job["layouts"]
        for index, game in enumerate(games):
            assert game["stage"]==job["stage"] and game["block"]==job["name"] and game["schema"]=="IB0002"
            assert game["seed"]==first+index and game["layout"] not in layouts and game["fingerprints"]==hashes
            assert 0 <= game["first"] < 4
            layouts.add(game["layout"])
            validate_game(game, cfg)
        stages[job["stage"]].extend(games)
        blocks.append(dict(name=job["name"], first=first, last=games[-1]["seed"],
                           layouts=len(games), planned=job["layouts"], sha256=checksum))
    return stages, blocks


def validate_game(game, cfg):
    if game["stage"]=="whole":
        assert [r["rotation"] for r in game["rotations"]]==list(range(4))
        for r in game["rotations"]:
            assert r["first"]==(game["first"]+r["rotation"])%4
            assert 0 <= r["changed"] <= r["eligible"] <= r["on"][1]
            assert r["changed"] or r["on"]==r["off"]
        return
    for field in ("guard", "p18"):
        plies = [r["ply"] for r in game["roots"] if r[field]]
        assert plies==sorted(set(plies)) and all(0 <= p < game["end"][1] for p in plies)
    for root in game["roots"]:
        assert root["rank"] in (9, 10, 11) and root["actor"]%2==root["area"]%2
        assert root["guard"] or root["p18"]
        assert not root["p18"] or root["first_response"]
        assert -1 <= root["flag_distance"] <= 130
        if root["old"]!=root["next"]:
            assert len(root["heuristic"])==cfg["repeats"] and len(root["native"])==3
        else:
            assert "heuristic" not in root and "native" not in root


def bootstrap(values, cfg):
    rng = Random(cfg["bootstrap_seed"])
    draws = cfg["bootstrap_draws"]
    if not hasattr(rng, "binomialvariate"):
        return interval(values, draws, cfg["bootstrap_seed"])
    # Equal cluster totals are exchangeable. Sequential binomials draw the
    # same multinomial counts as resampling each original layout separately.
    cells = sorted(Counter(values).items())
    population = len(values)
    lower, upper = [], []
    for _ in range(draws):
        unassigned = size = population
        lo = hi = count = 0
        for (a, b, n), frequency in cells:
            if not unassigned:
                break
            sampled = rng.binomialvariate(unassigned, frequency/size)
            unassigned -= sampled
            size -= frequency
            lo += sampled*a
            hi += sampled*b
            count += sampled*n
        if count:
            lower.append(100*lo/count)
            upper.append(100*hi/count)
    lower.sort()
    upper.sort()
    return [lower[int(.025*(len(lower)-1))], upper[int(.975*(len(upper)-1))]]


def estimate(values, cfg, transitions, repeats):
    pairs = sum(n for _, _, n in values)
    if not pairs:
        return dict(points=0)
    lo, hi = (100*sum(v[i] for v in values)/pairs for i in (0, 1))
    centered = [a*100-n*lo for a, _, n in values]
    se = sqrt(variance(centered)*len(values))/pairs
    p = erfc(lo/se/sqrt(2))/2 if se else float(lo<=0)
    ci = bootstrap(values, cfg)
    return dict(points=pairs//repeats, pairs=pairs, nonempty_layouts=sum(n>0 for _, _, n in values),
                estimate_pp=(lo+hi)/2, identified_pp=[lo, hi], ci_pp=ci,
                halfwidth_pp=(ci[1]-ci[0])/2, p_positive=p, transitions=dict(transitions))


def root_estimate(games, select, cfg, native=False):
    values, transitions = [], Counter()
    k = cfg["native_repeats"] if native else cfg["repeats"]
    for game in games:
        lo = hi = n = 0
        for root in game["roots"]:
            if not select(root):
                continue
            n += k
            if root["old"]==root["next"]:
                transitions["same_move->same_move"] += k
                continue
            legs = [(game["end"], root["native"])] if native else root["heuristic"]
            for old, new in legs:
                a, b = paired(old, new, root["actor"], transitions)
                lo += a
                hi += b
        values.append((lo, hi, n))
    return estimate(values, cfg, transitions, k)


def whole_estimate(games, cfg):
    values, transitions = [], Counter()
    for game in games:
        pairs = [paired(row["off"], row["on"], 0, transitions, not row["changed"]) for row in game["rotations"]]
        values.append((sum(a for a, _ in pairs), sum(b for _, b in pairs), len(pairs)))
    result = estimate(values, cfg, transitions, 1)
    rows = [row for game in games for row in game["rotations"]]
    return dict(result, changed_games=sum(bool(row["changed"]) for row in rows),
                changed_moves=sum(row["changed"] for row in rows),
                eligible=sum(row["eligible"] for row in rows), on_decisions=sum(row["on"][1] for row in rows))


def holm(hypotheses):
    bound = 0
    ordered = sorted(hypotheses, key=lambda result: result["p_positive"])
    for i, result in enumerate(ordered):
        bound = max(bound, min(1, (len(ordered)-i)*result["p_positive"]))
        result["p_holm"] = bound


def describe(roots, cfg):
    groups = {
        "flag_le2": lambda r: 0 <= r["flag_distance"] <= 2,
        "flag_ge3": lambda r: 3 <= r["flag_distance"] < 130,
        "flag_unreachable": lambda r: r["flag_distance"]==130,
        "flag_absent": lambda r: r["flag_distance"]==-1,
        "division": lambda r: r["rank"]==9,
        "corps": lambda r: r["rank"]==10,
        "marshal": lambda r: r["rank"]==11,
        "first": lambda r: r["first_response"],
        "later": lambda r: not r["first_response"],
        "own": lambda r: r["area"]==r["actor"],
        "partner": lambda r: r["area"]!=r["actor"],
        "changed": lambda r: r["old"]!=r["next"],
    }
    return {name: root_estimate(roots, lambda r: r["guard"] and pick(r), cfg) for name, pick in groups.items()}


def assess(h1, h2, h3, h4, cfg):
    holm([h2, h3])
    lower, upper = h4["ci_pp"]
    eq = cfg["whole_equivalence_pp"]
    return dict(h1=h1["estimate_pp"]>0 and h1["ci_pp"][0]>0,
                h2=h2["estimate_pp"]>0 and h2["p_holm"]<=cfg["alpha"],
                h3=h3["estimate_pp"]>0 and h3["p_holm"]<=cfg["alpha"],
                h4=lower>0 or upper<0 or (-eq<=lower<=upper<=eq))


def summarize(pilot):
    cfg = config()
    stages, blocks = load(cfg, pilot)
    roots, whole = stages["roots"], stages["whole"]
    def guard(r):
        return r["guard"]
    def p18(r):
        return r["p18"] and r["old"]!=r["next"]
    def senior(r):
        return r["guard"] and r["rank"]>=10
    h1, h2, h3 = (root_estimate(roots, select, cfg) for select in (guard, p18, senior))
    h4 = whole_estimate(whole, cfg)
    assessment = assess(h1, h2, h3, h4, cfg)
    holds, seconds = lock_holds(cfg["jobs"])
    by_root = [r for game in roots for r in game["roots"]]
    rates = dict(decisions=sum(game["end"][1] for game in roots),
                 eligible=sum(bool(r["guard"]) for r in by_root),
                 changed=sum(bool(guard(r) and r["old"]!=r["next"]) for r in by_root),
                 p18_opportunities=sum(bool(r["p18"]) for r in by_root),
                 p18_v3_bomb=sum(bool(r["p18"] and r["old_rank"]==2 and r["old"][1]==r["next"][1]) for r in by_root))
    native = {label: root_estimate(roots, select, cfg, native=True)
              for label, select in (("h1", guard), ("h2", p18), ("h3", senior))}
    return dict(h1=h1, h2=h2, h3=h3, h4=h4, gates=assessment, native=native,
                descriptive=describe(roots, cfg), rates=rates, blocks=blocks, lock_holds=holds, lock_seconds=seconds)

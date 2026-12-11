"""Freeze the SA sample plan, discovery nominations and deterministic receipt tables."""

from collections import Counter
from math import ceil, floor
from pathlib import Path
import json
import subprocess
import sys

from run import CONFIG, EXE, ROOT, WORK, digest, fingerprints, rows, settings
from score_audit import (LINEUPS, SEATS, TERMS, collinearity, confirm, contrasts, grouped, legs,
                         nominate, np, panel, scores)
from uncertainty import envelope


def pilot(games, cfg):
    x, final, _, layout = contrasts(games, "v3")
    check = collinearity(x, cfg)
    support = [len(set(layout[abs(x[:, i]) > 1e-10])) for i in range(len(TERMS))]
    means, candidate_variance, paired_variance = [], [], []
    for game in games:
        diffs = []
        for root in game["roots"]:
            values = [scores(c["heuristic"], root["actor"]) for c in root["candidates"]]
            candidate_variance.extend(v.var(ddof=1) for v in values)
            diffs.extend(v-values[0] for v in values[1:])
        paired_variance.extend(np.var(diffs, axis=1, ddof=1))
        means.append(np.mean(diffs, axis=0))
    repeats = cfg["pilot_repeats"]
    estimates = np.array(means)
    mc = float(estimates.var(axis=1, ddof=1).mean())
    between = float(estimates.mean(axis=1).var(ddof=1) - mc/repeats)
    if between <= 0:
        raise ValueError("pilot could not resolve the between-layout variance for sizing")
    k = max(2, ceil(2*mc/between))  # Monte Carlo variance at most half the layout variance.
    lanes = [0.] * cfg["lanes"]
    for game in games:
        i = int(np.argmin(lanes))
        lanes[i] += game["seconds"]
    # Assume all measured runtime scales with K and reserve 20% of the formal budget.
    projected_layout_seconds = max(lanes)/len(games) * max(1., k/repeats)
    count = 25*floor(.8*cfg["formal_seconds"]/(2*25*projected_layout_seconds))
    # Planning-only linearized cluster uncertainty, avoiding pilot terms supported by fewer than four layouts.
    stable = [g for g in check["groups"] if min(support[i] for i in g) >= 4]
    design = grouped(x, stable)
    power = {}
    for lineup in LINEUPS:
        _, _, y, _ = contrasts(games, lineup)
        beta = np.linalg.lstsq(design, y, rcond=None)[0]
        lam = final @ y / (final @ final)
        impacts = []
        for family in sorted(set(layout)):
            idx = layout == family
            db = np.linalg.solve(design.T @ design, design[idx].T @ (y-design@beta)[idx])
            dl = final[idx] @ (y-lam*final)[idx] / (final @ final)
            impacts.append(np.r_[dl, (db-dl*beta/lam)/lam])
        se = np.linalg.norm(impacts, axis=0)
        power[lineup] = dict(lambda_pp=float(lam), lambda_layouts=ceil(len(games)*(1.96*se[0]/lam)**2),
                            effects={"+".join(TERMS[i] for i in g): dict(rho=float(r),
                                     layouts_at_delta=ceil(len(games)*(3.6*s/cfg["delta"])**2),
                                     layouts_at_pilot_effect=ceil(len(games)*(3.6*s/max(cfg["delta"],abs(r-1)))**2))
                                     for g, r, s in zip(stable, beta/lam, se[1:])})
    return dict(layouts=len(games), points_per_layout=dict(Counter(g["audited"] for g in games)),
                k=k, per_stage=count, projected_layout_seconds=projected_layout_seconds,
                candidate_noise_pp=float(np.sqrt(np.mean(candidate_variance)/k)),
                paired_noise_pp=float(np.sqrt(np.mean(paired_variance)/k)),
                between_layout_pp2=between, monte_carlo_pp2=mc/k,
                v3_between_layout_pp2=float(np.var([np.mean(contrasts([g], "v3")[2]) for g in games], ddof=1)),
                support=dict(zip(TERMS,support)), power=power, collinearity=check)


def job(cfg, plan, stage, block):
    blocks = 2
    start = cfg[f"{stage}_seed"] + plan["per_stage"]*block//blocks
    stop = cfg[f"{stage}_seed"] + plan["per_stage"]*(block+1)//blocks
    timeout = (cfg["formal_seconds"]-40)//(2*blocks)
    assert timeout < cfg["block_seconds"]
    source = "tests/sa/run.py"
    return dict(program=source, sha256=digest(ROOT/source),
                sources=["tests/sa/collect.cpp", "private/v3_native/choice.cpp", "private/v3_native/scoring.cpp",
                         "private/v3_native/player.h", "sim/private_session.h", "tools/score_audit.py"],
                pins={str(p.relative_to(ROOT)): digest(p) for p in (EXE, CONFIG, ROOT/cfg["rules"],
                      ROOT/cfg["observation"], WORK/"plan.json")},
                command=[stage,"{start}","{stop}",str(plan["k"]),str(timeout-10),"{output}","{heartbeat}"],
                blocks=[dict(seed=start,start=start,stop=stop)], output_dir=f"build/sa/{stage}-{block}",
                heartbeat="heartbeat.json", timeout_seconds=timeout, idle_seconds=90,
                retries=0, min_free_bytes=50_000_000, max_isolation_rate=0, max_consecutive_failures=1,
                canary_every=2)


def read_panel(stage):
    games = []
    for block in range(2):
        directory = WORK / f"{stage}-{block}"
        path = directory / "block-000000.bin"
        (seal,) = rows(directory / "manifest.jsonl")
        assert seal == dict(index=0, sha256=digest(path)), f"SA {stage} block seal differs"
        games.extend(rows(path))
    return games


def record(path, value):
    data = json.dumps(value, indent=2, sort_keys=True, allow_nan=False)+"\n"
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(data)


def discover(games, cfg):
    structure = collinearity(contrasts(games, "v3")[0], cfg)
    results = panel(games, structure["groups"], cfg)
    return dict(structure=structure, nominations=nominate(results,cfg),
                unknown_bounds={name: envelope(games,name,structure["groups"],cfg) for name in LINEUPS},
                seals=[digest(WORK/f"discovery-{block}/block-000000.bin") for block in range(2)])


def summarize(pilot_plan, games, discovery, frozen, cfg):
    discovery_panel = panel(discovery, frozen["structure"]["groups"], cfg)
    structure = collinearity(contrasts(games, "v3")[0], cfg)
    confirmation = panel(games, frozen["structure"]["groups"], cfg)
    confirmed = confirm(frozen["nominations"], confirmation, structure["groups"])
    bounds = {name: envelope(games,name,frozen["structure"]["groups"],cfg) for name in LINEUPS}
    for name, entries in confirmed.items():
        if bounds[name] is None:
            continue
        for term in tuple(entries):
            interval = bounds[name]["intervals"].get(term)
            direction = frozen["nominations"][name][term]
            if interval and all((limit-1)*direction > 0 for limit in interval):
                entries[term] = interval
            else:
                del entries[term]
    return dict(pilot=pilot_plan, discovery=discovery_panel, confirmation=confirmation,
                frozen=frozen, confirmation_structure=structure, confirmation_unknown_bounds=bounds, confirmed=confirmed)


def collect_stage(cfg, stage):
    plan = json.loads((WORK/"plan.json").read_bytes())
    if stage == "confirmation":
        assert (WORK/"nominations.json").exists(), "freeze discovery before confirmation"
        assert not any((WORK/f"confirmation-{i}").exists() for i in range(2)), "confirmation already opened"
    for block in range(2):
        spec_path = WORK / f"{stage}-{block}.json"
        spec = job(cfg, plan, stage, block)
        if stage == "confirmation":
            spec["pins"]["build/sa/nominations.json"] = digest(WORK/"nominations.json")
        record(spec_path, spec)
        subprocess.run([sys.executable, "tools/cpu_lock.py", "--", sys.executable, "tools/run_job.py", spec_path],
                       cwd=ROOT, check=True)


def main():
    cfg = settings()
    action = sys.argv[1]
    if action == "size":
        games = rows(WORK/"pilot.jsonl")
        assert len(games) == cfg["pilot_layouts"] and sum(g["audited"] for g in games) == 50
        plan = pilot(games, cfg)
        assert plan["per_stage"] > 25 and any(
            plan["per_stage"] >= max(a["lambda_layouts"], v["layouts_at_pilot_effect"])
            for a in plan["power"].values() for v in a["effects"].values())
        record(WORK/"plan.json", plan)
        print(json.dumps(plan))
    elif action in ("discovery", "confirmation"):
        collect_stage(cfg, action)
    elif action == "freeze":
        frozen = discover(read_panel("discovery"), cfg)
        record(WORK/"nominations.json", frozen)
        print(json.dumps(frozen["nominations"]))
    else:
        raise ValueError(f"unknown SA evidence action {action}")


if __name__ == "__main__":
    main()

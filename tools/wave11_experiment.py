"""Frozen inputs, paired four-dark native arenas and measured search diagnostics."""
import hashlib
import json
import statistics
import time
from pathlib import Path

from serial_public_value_calibration import paired_interval
from serial_wave11a import WORK, PROFILES, ROOT, native, build, read, write_receipt
from wave4_kernels_audit import load

SEEDS = {"pilot": 1102000, "fit1": 1103100, "gate1": 1103200, "fit2": 1103300,
         "gate2": 1103400, "speed": 1104100}
PROMPT = Path.home() / ".codex/visualizations/2026/11/25/01a2110f-857b-7223-9248-3b9172ad5e2f/PROMPT_junqi_ai_v8.md"
BASE = WORK / "generation0.bin"
PRIOR = WORK / "prior.txt"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frozen():
    files = [WORK / "policy.exe", PRIOR, PROMPT, *PROFILES.values(), ROOT / "ops/research-plans/wave11a.md",
             *(ROOT / "tests").glob("wave11*.h"), ROOT / "tests/m1_prototype.cpp"]
    return {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name: digest(p) for p in files}


def cold():
    build(WORK)
    dataset = next((ROOT / "build/wave2-policy-fit").glob("*/cell0.txt"))
    reveal = dataset.with_name("cell2.txt")
    rows = native("dark", "w11-cold", dataset, reveal, BASE)
    rules = {mode: native(mode, "w11-isolate", BASE, PRIOR) for mode in PROFILES}
    assert all(set(r.values()) == {16} for r in rules.values())
    assert rows["reveal_pre"] and rows["reveal_post"]
    import shlex
    training = {}
    for profile, manifest in zip(PROFILES, (dataset, reveal), strict=True):
        training[profile] = [(line.split()[0:2], digest(Path(shlex.split(line)[2]))) for line in manifest.read_text().splitlines()]
    write_receipt(WORK / "freeze.json", dict(files=frozen(), parentsha=digest(BASE), seed_starts=SEEDS,
                  families=4, cold=rows, training=training, isolation=rules))


def verify():
    seal = read(WORK / "freeze.json")
    current = frozen()
    main = ROOT / "tests/m1_prototype.cpp"
    relative = str(main.relative_to(ROOT))
    if current[relative] != seal["files"][relative]:
        # A historical binary used these four literal includes at this exact site.
        # Admit grouping only if expanding it reproduces the original source byte for byte.
        header = (ROOT / "tests/w11_pilot.h").read_bytes().splitlines()
        if not header[0].startswith(b"//") or not all(line.startswith(b'#include "') for line in header[1:]):
            raise ValueError("unrecognized pilot include group")
        expanded = main.read_bytes().replace(b'#include "w11_pilot.h"', b"\n".join(header[1:]))
        current[relative] = hashlib.sha256(expanded).hexdigest()
    if current != seal["files"] or digest(BASE) != seal["parentsha"] or seal["seed_starts"] != SEEDS:
        raise ValueError("pilot inputs changed after freeze")


def game(out, rule, seed, team, arm, candidate=BASE, parent=BASE, collect=False):
    out.mkdir(exist_ok=True, parents=True)
    stem = out / f"{rule}-{seed}-{team}-a{arm}"
    receipt, data = stem.with_suffix(".json"), stem.with_suffix(".txt")
    identity = dict(candidate=digest(candidate), parent=digest(parent), collect=collect, rule=rule,
                    rules=digest(PROFILES[rule]), seed=seed, team=team, arm=arm, freeze=digest(WORK / "freeze.json"))
    if receipt.is_file():
        r = read(receipt)
        if r["identity"] != identity or r["data"] != digest(data):
            raise ValueError("checkpoint does not match frozen game or targets")
        return r
    tmp = data.with_suffix(".partial")
    result = native(rule, "w11-game", candidate, parent, PRIOR, seed, team, arm, int(collect), tmp)
    tmp.replace(data)
    result.update(identity=identity, data=digest(data))
    write_receipt(receipt, result)
    return result


def delta(left, right):
    diffs = []
    for (a, b) in zip(left, right, strict=True):
        assert a["opening"] == b["opening"]
        if min(a["score"], b["score"]) < 0:
            return None
        diffs.append(50 * (a["score"] - b["score"]))
    return statistics.mean(diffs)


def paired(group_a, group_b):
    families = []
    for i in range(0, len(group_a), 2):
        d = delta(group_a[i:i+2], group_b[i:i+2])
        if d is not None:
            families.append(d)
    return dict(families=families, points=statistics.mean(families) if families else None,
                ci=paired_interval(families) if len(families)>1 else None,
                coverage=len(families)*2/len(group_a))


def diagnostics(rows):
    fields = ("attempts", "complete", "overrides", "held", "world_flips", "low_prior_winners",
              "ally", "ally_match", "ally_abstain", "enemy_replies", "extensions", "reply_tests", "reply_flips",
              "terminal_leaves", "hindsight_sum", "posterior_s", "search_s", "native_s")
    return {key: sum(r[key] for r in rows) for key in fields}


def pilot():
    verify()
    report = {}
    for profile in PROFILES:
        groups = [[game(WORK / "pilot", profile, seed, team, arm)
                   for seed in range(SEEDS["pilot"], SEEDS["pilot"]+4) for team in range(2)] for arm in range(3)]
        report[profile] = dict(learn_vs_bare=paired(groups[2], groups[0]), learn_vs_constant=paired(groups[2], groups[1]),
                               constant_vs_bare=paired(groups[1], groups[0]), stats=diagnostics(groups[2]),
                               wdl=[[sum(r["score"] == v for r in arm) for v in (2,1,0,-1)] for arm in groups])
    write_receipt(WORK / "pilot.json", report)


def probe(label, profile, opening, first, prefix, move):
    events = WORK / (label+".moves")
    events.write_text("".join(f"{e[2]} {e[3]}\n" for e in prefix), encoding="ascii")
    row = native(profile, "w11-probe", BASE, PRIOR, opening, first, *move, events)
    return dict(label=label, rule=profile, move=move, ply=len(prefix)+1, opening=digest(opening), **row)


def probes():
    from wave9_matches import tables
    verify()
    checker = load(ROOT / "build/wave7/preflight_complete.py")
    ref = read(ROOT / "build/wave9/collateral.json")["cases"][0]
    saved = next(g for g in checker.collect_sample_games(ROOT/"build/wave6/arena",4)[ref["profile"]+"_win"]
                 if (g[0],g[1],g[4]) == (ref["source"],ref["table"],ref["team"]))
    rows = [probe("sacrifice",saved[2],checker.find_opening_file(ROOT,saved[0],saved[1]),saved[3],
                  saved[5][:ref["ply"]-1],ref["moves"][0])]
    for r in read(ROOT/"build/wave9/joint-forks.json")["rows"]:
        if r["label"] != "camp" or r["actual"] not in ([41,46],[52,48]):
            continue
        rec = read(ROOT/"build/wave9/arena"/f'{r["mode"]}-geo-v7-v3'/(r["leg"]+".json"))
        rows.append(probe(f'camp-{r["mode"]}-{r["ply"]}',r["mode"],tables("geo")[r["table"]][2],rec["first"],
                          rec["game"]["events"][:r["ply"]-1],r["alternate"]))
    assert len(rows)>=3 and rows[0]["included_of_256"]>0
    write_receipt(WORK/"probes.json",rows)


def execute(stage):
    if stage in ("cold","pilot","probes"):
        return {"cold":cold,"pilot":pilot,"probes":probes}[stage]()
    from wave11_loop import route
    return route(stage)

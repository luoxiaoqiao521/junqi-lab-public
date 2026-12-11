"""Replay the archived EG full-visibility panel and compare optional prover arms."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from random import Random
import subprocess
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/fp"
EXE = WORK / "bench.exe"
CONFIG = ROOT / "config/fp-prover-speed.json"
RULES = [ROOT / f"config/ruleset-selfplay{suffix}-cw.json" for suffix in ("", "-reveal")]
VC = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat")
ARMS = {"stock": 0, "table": 1, "binary": 2, "ordering": 4, "forcing": 8}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(reference):
    WORK.mkdir(parents=True, exist_ok=True)
    old = subprocess.check_output(["git", "show", f"{reference}:sim/tactical_search.h"], cwd=ROOT)
    (WORK / "stock.h").write_bytes(old.replace(b"namespace jq::tactical", b"namespace jq::fp_stock"))
    sources = ("core/board.cpp", "core/layout.cpp", "core/rules.cpp", "core/state.cpp", "tests/fp/bench.cpp")
    inputs = " ".join(f'"{ROOT / path}"' for path in sources)
    command = (f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 '
               f'/DFP_FROZEN_STOCK /I"{ROOT / "sim"}" {inputs} /Fe:"{EXE}"')
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=WORK, check=True, timeout=120)
    subprocess.run([EXE, *RULES], check=True, timeout=30)


def load_panel(source, cfg):
    if digest(source) != cfg["eg_sha256"]:
        raise ValueError("EG archive hash differs")
    games = [json.loads(line) for line in source.read_bytes().splitlines()]
    full = [g for g in games if g["focal"] < 0]
    ids = []
    for g in full:
        assert g["schema"] == "EG0001" and g["rules_sha256"] == digest(RULES[g["reveal"]])
        assert [r["ply"] for r in g["roots"]] == list(range(g["plies"]))
        ids.extend((g["seed"], r["ply"]) for r in g["roots"])
    assert len(full) == cfg["games"] and len({g["layout"] for g in full}) == cfg["games"]
    assert len(ids) == len(set(ids)) == cfg["roots"]
    return full, ids


def panel_file(label, games, selected):
    target = WORK / f"{label}.txt"
    with target.open("w", encoding="ascii") as file:
        for g in games:
            print(g["seed"], int(g["reveal"]), g["first"], g["layout"], g["plies"], g["result"], file=file)
            for r in g["roots"]:
                print(int((g["seed"], r["ply"]) in selected), r["actor"], *r["old"], r["pieces"], file=file)
    return target


def read_arm(path):
    with path.open(encoding="utf-8") as stream:
        meta = json.loads(next(stream))
        return meta, [json.loads(line) for line in stream]


def summarize(rows, depth):
    def percent(fraction):
        return sorted(r[9] for r in rows)[ceil(fraction*len(rows))-1]/1e6

    cpu_seconds = sum(r[10] for r in rows)/1e9
    changes = [f"{r[0]}:{r[1]}" for r in rows if r[8]]
    return dict(roots=len(rows), proofs=sum(r[7] for r in rows), changes=len(changes),
                change_ids=changes, disagreements=sum(r[3] != 0 and not r[7] for r in rows),
                cpu_seconds=cpu_seconds, per_minute=60*len(changes)/cpu_seconds,
                p50_ms=percent(.5), p99_ms=percent(.99),
                max_table_bytes=max(r[12] for r in rows), exhausted=sum(r[6] for r in rows),
                complete=sum(not r[6] for r in rows),
                depth_histogram=dict(sorted(Counter(r[4] for r in rows).items())),
                reached_depth=sum(r[4] == depth for r in rows))


def compare(stock, candidate):
    assert [(r[0], r[1], r[2]) for r in stock] == [(r[0], r[1], r[2]) for r in candidate]
    both = [(a, b) for a, b in zip(stock, candidate) if not a[6] and not b[6]]
    differences = [f"{a[0]}:{a[1]}" for a, b in both if (a[3], a[5]) != (b[3], b[5])]
    transitions = Counter((status(a), status(b)) for a, b in zip(stock, candidate))
    return dict(both_complete=len(both), disagreements=differences,
                transitions={f"{a}/{b}": n for (a, b), n in sorted(transitions.items())})


def efficiency_order(summary):
    return -summary["per_minute"], summary["p99_ms"]


def combinations(info):
    ranked = sorted((name for name in ARMS if name != "stock"), key=lambda name: efficiency_order(info[name]))
    return {f"combo-{count}": sum(ARMS[arm] for arm in ranked[:count]) for count in (2, 3, 4)}


def status(row):
    return "changed" if row[8] else "unknown" if row[6] else "unchanged"


def measure(label, panel, mask, depth, nodes, games, selected, cfg, deadline=None, reference=False,
            reuse=False):
    path = WORK / f"{label}.jsonl"
    meta = dict(schema=cfg["schema"], arm=mask, depth=depth, nodes=nodes, seed=cfg["seed"], frozen=reference,
                config_sha256=digest(CONFIG), exe_sha256=digest(EXE), eg_sha256=cfg["eg_sha256"],
                reference_commit=cfg["reference"], layouts={str(g["seed"]): g["layout"] for g in games},
                rules_sha256=[digest(path) for path in RULES],
                observation_sha256=[next(g["observation_sha256"] for g in games if g["reveal"] == reveal)
                                    for reveal in (False, True)])
    if not reuse:
        with path.open("xb") as output, panel.open("rb") as stream:
            output.write((json.dumps(meta)+"\n").encode())
            output.flush()
            timeout = deadline-monotonic() if deadline is not None else 1100
            subprocess.run([EXE, *RULES, str(mask), str(depth), str(nodes), str(int(reference))],
                           stdin=stream, stdout=output, timeout=max(.001, timeout), check=True)
    recorded, rows = read_arm(path)
    assert recorded == meta
    assert len(rows) == len(selected) and {(r[0], r[1]) for r in rows} == selected
    totals = summarize(rows, depth)
    totals["profiles"] = [summarize([r for r in rows if r[2] == reveal], depth)
                          for reveal in (0, 1)]
    print(json.dumps(dict(run=label, **{k: v for k, v in totals.items()
                                      if k not in {"change_ids", "profiles"}})), flush=True)
    return rows, totals


def save(name, payload):
    (WORK / f"{name}.json").write_text(json.dumps(payload, indent=2)+"\n", encoding="utf-8")


def run_sample(cfg, games, sample, resume_stock_seconds):
    depth, nodes = cfg["depth"], cfg["nodes"]
    started = monotonic()-resume_stock_seconds
    deadline = started+cfg["sample_seconds"]
    panel = panel_file("sample", games, sample)
    info = {}
    stock = None
    for name, mask in ARMS.items():
        rows, info[name] = measure(f"sample-{name}", panel, mask, depth, nodes, games,
                                   sample, cfg, deadline, reference=(mask == 0),
                                   reuse=(mask == 0 and resume_stock_seconds > 0))
        if stock is None:
            stock = rows
        pairing = compare(stock, rows)
        info[name].update(pairing)
        save("sample", info)
        if pairing["disagreements"]:
            raise ValueError(f"FP stock disagreement in {name}: {pairing['disagreements']}")
    info["standalone_seconds"] = monotonic()-started
    combos = combinations(info)
    for label, mask in combos.items():
        rows, result = measure(f"sample-{label}", panel, mask, depth, nodes, games, sample, cfg, started+1050)
        result.update(compare(stock, rows), mask=mask, components=[a for a in ARMS if ARMS[a]&mask])
        info[label] = result
        save("sample", info)
        if result["disagreements"]:
            raise ValueError(f"FP stock disagreement in {label}: {result['disagreements']}")
    best = min(combos, key=lambda label: efficiency_order(info[label]))
    info["combined"] = dict(info[best], source=best)
    info["elapsed_seconds"] = monotonic()-started
    save("sample", info)


def run(cfg, games, ids, phase, resume_stock_seconds=0):
    depth, nodes = cfg["depth"], cfg["nodes"]
    sample = set(Random(cfg["seed"]).sample(ids, cfg["sample"]))
    if phase == "sample":
        return run_sample(cfg, games, sample, resume_stock_seconds)

    info = json.loads((WORK / "sample.json").read_bytes())
    mask = info["combined"]["mask"]
    if phase.startswith("full-"):
        selected = set(ids)
        panel = panel_file("full", games, selected)
        arm = 0 if phase == "full-stock" else mask
        rows, result = measure(phase, panel, arm, depth, nodes, games, selected, cfg)
        if arm:
            _, stock = read_arm(WORK / "full-stock.jsonl")
            result.update(compare(stock, rows))
        save(phase, result)
        if result.get("disagreements"):
            raise ValueError(f"FP full stock disagreement: {result['disagreements']}")
    elif phase == "online":
        panel = panel_file("online", games, sample)
        _, result = measure(phase, panel, mask, depth, cfg["online_nodes"], games, sample, cfg)
        save(phase, result)
    else:
        selected = set(Random(cfg["seed"]+1).sample(ids, cfg["pilot_roots"]))
        panel = panel_file("pilot", games, selected)
        results = {}
        for pilot_depth, budget in cfg["pilot"]:
            for name, arm in (("stock", 0), ("combined", mask)):
                label = f"pilot-{pilot_depth}-{name}"
                _, results[label] = measure(label, panel, arm, pilot_depth, budget, games, selected, cfg)
                save("pilot", results)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("build", "sample", "full-stock", "full-combined", "online", "pilot"))
    parser.add_argument("--eg", type=Path)
    parser.add_argument("--resume-stock-seconds", type=float, default=0)
    arg = parser.parse_args()
    cfg = json.loads(CONFIG.read_bytes())
    if arg.resume_stock_seconds and (arg.phase != "sample" or
                                    not 0 < arg.resume_stock_seconds < cfg["sample_seconds"]):
        parser.error("--resume-stock-seconds requires sample and its prior elapsed time")
    if arg.phase == "build":
        build(cfg["reference"])
    else:
        if not arg.eg:
            parser.error("--eg requires the frozen EG small.jsonl")
        run(cfg, *load_panel(arg.eg, cfg), arg.phase, arg.resume_stock_seconds)


if __name__ == "__main__":
    sys.exit(main())

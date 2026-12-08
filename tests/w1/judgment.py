"""Measure W1 on the sealed J1 roots, emitting aggregate counts only."""

import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import j1_bench as j1


def main():
    root_file = j1.WORK / "roots.json"
    root_sha = j1.digest(root_file)
    if root_sha != "cc7e01e3c38b257f9effded554eb6d2a481c6ddf10a799eecadfac3e3c5c82f5":
        raise ValueError("incorrect J1 roots")
    roots = j1.read(root_file)
    header = roots["header"]
    pins = header["input_hashes"]
    j1.B1.verify_trace_seal()
    if (header != j1.read(j1.WORK / "panel.json")["header"] or len(roots["roots"]) != 6710
            or pins["human"] != j1.read(j1.HUMAN_STATS)["seal"] or pins["human"] != j1.digest(j1.HUMAN)
            or pins["prior"] != j1.PRIOR_HASH or pins["prior"] != j1.digest(j1.PRIOR)
            or pins["t1"] != j1.B1.TRACE_SHA or pins["panel"] != j1.PANEL_SHA
            or header["rules"] != [j1.digest(path) for path in j1.RULES]
            or header["observation"] != [j1.digest(path) for path in j1.OBSERVATIONS]):
        raise ValueError("incorrect J1 root envelope")
    selection = j1.index_roots((game, ply) for game, ply, *_ in roots["roots"])
    work = j1.ROOT / "build/w1"
    work.mkdir(exist_ok=True)
    selection_file = work / "judgment-selection.json"
    j1.freeze(selection_file, selection)
    j1.ENGINE = j1.ROOT / "build/w1_immediate_win.exe"
    results = {}
    for policy in j1.POLICIES:
        output = work / "judgment-result.json"
        start = perf_counter()
        if j1.block("choose", str(j1.SEED), 0, j1.TOTAL, output, work / "heartbeat.json", selection_file, policy):
            raise ValueError("native benchmark failed")
        result = j1.read(output)
        if result["roots"] != 6710 or result["missed_after"] or result["unproven_changes"]:
            raise ValueError("W1 judgment gate failed")
        results[policy] = dict(result, seconds=round(perf_counter()-start, 3))
    result = dict(root_sha256=root_sha, program_sha256=j1.digest(j1.ENGINE), policies=results)
    j1.atomic(work / "judgment.json", result)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(f"W1 judgment failed ({type(error).__name__})")

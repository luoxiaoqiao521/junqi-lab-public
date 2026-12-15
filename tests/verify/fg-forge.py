"""FG integration checks against the local measurements for the selected rules."""
from pathlib import Path
import copy
import json
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/forge"))
from records import C, CFG, OUT, EXE, HOME, invoke, rows, metadata, digest
from measure import evidence, sequential, bins
from ladder import next_stage, clock_nodes
from library import PANEL, library, stratified_sample
from legacy import interval, judged, JUDGE


def configuration():
    # Check current source via the standard target. Keep the measured private binary frozen for replay.
    current = ROOT / "build/forge.exe"
    if not invoke("check", exe=current)[0]["ok"] or not invoke("check")[0]["ok"]:
        return False
    sections = ("v5","simulation","S","C","cycle","round2","round3","round4")
    missing = [(k,) for k in C] + [(section,k) for section in sections if section in C for k in C[section]]
    with tempfile.TemporaryDirectory(dir=HOME) as directory:
        for keys in missing:
            obj = copy.deepcopy(C)
            del (obj if len(keys)==1 else obj[keys[0]])[keys[-1]]
            f = Path(directory) / "bad.json"
            f.write_text(json.dumps(obj))
            if subprocess.run([current, f, "check"], capture_output=True).returncode == 0:
                return False
    return (C["rules"], C["observation"]) in (
        ("config/ruleset-selfplay-cw.json", "config/observation-full.json"),
        ("config/ruleset-selfplay-cw-v2.json", "tests/forge/observation-full-v2.json"))


def controls():
    # The standard target compiles without the frozen v3 assets.
    fixture = invoke("fixtures", exe=ROOT / "build/forge.exe")[0]
    try:
        bins([{"deal": 1, "a_team": 0}])
        return False
    except ValueError:
        pass
    return (fixture["ok"] and next_stage({}, False) == "S" and next_stage({}, True) == "C"
            and next_stage({"S": {"decision": 1}}, False) == "C"
            and all(next_stage({"S": {"decision": d}}, False) is None for d in (-1, 0))
            and clock_nodes(20000, 3000, 2000) == 30000
            and sequential("S", [4]*20)["pairs"] == 19
            and sequential("C", [4]*60)["pairs"] == 53
            and sequential("S", [0]*100)["decision"] == -1
            and sequential("C", [2]*2)["decision"] != 1)


def stats_ok(summary):
    sim = summary["simulations"]
    expected = [(stage, x) for stage in "SC" for x in (-20, 0, 10, 20, 30, 60, 160)]
    return ([(r["stage"], r["elo"]) for r in sim] == expected
            and all(r["pass_error"] and r["repeats"] >= 2000 and 0 < r["mean"] <= 1000 for r in sim)
            and all(C[k] == dict(elo0=0, elo1=e, alpha_percent=5, beta_percent=5, cap=1000)
                    for k, e in (("S", 60), ("C", 20)))
            and summary["S"]["pairs"] == 19 and summary["S"]["decision"] == 1
            and abs(summary["S"]["llr"]-2.99847983484845) < 1e-9
            and summary["C_replay"]["pairs"] == 53)


def historical(summary):
    recall, precision = summary["recall"], summary["precision"]
    return (recall["games"] == recall["files"] == 78 and recall["decisions"] == 11558
            and recall["table"] == {"P20": [226,226,0], "P21": [332,358,0], "P19": [228,303,0]}
            and precision["n"] == 370 and precision["games"] == 40
            and [r["n"] for r in precision["table"]] == [140,90,70,70]
            and [r["transitions"] for r in precision["table"]] == [[16,122,2],[9,70,11],[8,56,6],[9,53,8]]
            and [round(v, 3) for v in precision["table"][0]["ci"]] == [.086,.036,.139])


def archived_judge():
    old, _ = judged(JUDGE / "v5j")
    seen = set()
    for game in rows(OUT / "judgments.jsonl"):
        name = f"d{game['deal']}_t{game['a_team']}.moves"
        for f in game["findings"]:
            key = (name, f["ply"])
            if key not in old:
                continue
            r = old[key]
            if any(r[k] != f[k] for k in ("best", "played", "depth")):
                return False
            if abs(r["loss"]-f["loss"]) > max(1e-5, abs(r["loss"])*1e-5):
                return False
            seen.add(key)
    return len(seen) == len(old) == 2096


def library_ok(panel):
    expected = library()
    if len(expected) != len(panel) or len(panel) < max(200, C["library_min"]):
        return False
    for r, ref in zip(panel, expected):
        if (any(r[k] != v for k, v in ref.items()) or r["depth"] < 2 or min(r["loss"], r["previous"]) < 2
                or r["best"] == r["played"] or len(r["prefix"]) != r["ply"] or r["pv"][0] != r["played"]):
            return False
    sample = {r["position"]: r for r in stratified_sample(panel)}
    pairs = list(rows(OUT / "continuations.jsonl"))
    if len(sample) != len(pairs) or set(sample) != {r["position"] for r in pairs}:
        return False
    for pair in pairs:
        ref = sample[pair["position"]]
        a, b = pair["arms"]
        if ((a["score"], a["plies"], a["result"]) != (ref["played_score"], ref["played_plies"], ref["result"])
                or pair["delta"] != b["score"]-a["score"]):
            return False
    return sum(r["delta"] for r in pairs) > 0


def timing(panel):
    baseline, = rows(OUT / "baseline.jsonl")
    proof, = rows(OUT / "proof-library.jsonl")
    probe, = rows(OUT / "probe-v5rt.jsonl")
    anchor, = rows(OUT / "probe-v4.jsonl")
    return (baseline["count"] == len(panel) == baseline["same_played"] and baseline["hits"] == 0
            and proof["count"] == 200 and proof["proof_seconds"] > 0 and proof["proof_nodes"] > 0
            and probe["count"] == anchor["count"] == probe["same_played"] == 200
            and 0 < baseline["wall_seconds"] <= C["quick_seconds"] and min(anchor["nps"], probe["nps"]) > 0
            and all(x["move"] == y["move"] and x["depth"] == y["depth"]
                    for x,y in zip(proof["results"], baseline["results"][:200], strict=True)))


def package_ok():
    diag, = rows(OUT / "diagnostic.jsonl")
    totals = [r["total_loss"] for r in diag["ranking"]]
    return (diag["B"] == "v4" and diag["judged"] == diag["plies"] and bool(totals)
            and totals == sorted(totals, reverse=True)
            and all(t["decision"]["judge"]["ply"] == t["ply"] for t in diag["turns"])
            and any("slice" in t["hindsight"] for t in diag["turns"])
            and all("first_drop" not in t["decision"] for t in diag["turns"]))


def main():
    if "round2" in C:
        if "round4" in C:
            from verify_fourth import verify, SUMMARY
        elif "round3" in C:
            from verify_third import verify, SUMMARY
        else:
            from verify_second import verify, SUMMARY
        checks = dict(configuration=configuration(), controls=controls(), **verify())
        report, = rows(SUMMARY)
        print(json.dumps(dict(gates=checks, cycle_verdict=report["cycle_verdict"], elapsed=report["elapsed"],
                              champion=report["champion"], summary_hash=digest(SUMMARY), **metadata()), sort_keys=True))
        return int(not all(checks.values()))
    if C["rules"] == "config/ruleset-selfplay-cw-v2.json":
        from verify_v2 import gates, RESULTS
        checks = dict(configuration=configuration(), controls=controls(), **gates())
        r, = rows(RESULTS)
        print(json.dumps(dict(gates=checks, result_sha256=digest(RESULTS), current_program=digest(ROOT/"build/forge.exe"),
                              elapsed=r["elapsed"],
                              pairs={k:v["pairs"] for k,v in r["singles"].items()}, **metadata()), sort_keys=True))
        return int(not all(checks.values()))
    summary = evidence()
    aa = summary["aa"]
    panel = list(rows(PANEL))
    meta = list(rows(OUT / "metrics.jsonl"))[-1]
    checks = dict(configuration=configuration(), controls=controls(),
                  reproduction=summary["games"] == 80 and summary["game_plies"] == 8869,
                  aa=aa["identical"] and aa["delta"] == 0 and all(aa[s]["decision"] != 1 for s in "SC"),
                  sequential=stats_ok(summary), archive=historical(summary), judge=archived_judge(),
                  problems=library_ok(panel), timing=timing(panel), diagnostics=package_ok(),
                  metrics=meta["verified"] == len(panel) and meta["aa_false_accept"] == 0)
    deltas = [r["delta"] for r in rows(OUT / "continuations.jsonl")]
    print(json.dumps(dict(gates=checks, games=summary["games"], stop=summary["S"]["pairs"], problems=len(panel),
                          matched=len(deltas), interval=interval(deltas), hits=meta["baseline_hits"],
                          panel_sha256=digest(PANEL), **metadata()), sort_keys=True))
    return int(not all(checks.values()))


if __name__ == "__main__":
    os.chdir(ROOT)
    if "FG_DEADLINE" not in os.environ:
        sys.exit(subprocess.call([sys.executable, "tests/forge/block.py", sys.executable, __file__]))
    sys.exit(main())

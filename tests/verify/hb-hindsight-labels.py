"""Verify the frozen HB evidence and the permanent referee fixtures."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "build/hb"
RULES = ROOT / "config/ruleset-selfplay.json"
HUMAN = ROOT / "config/ruleset.json"
REVEAL = ROOT / "config/ruleset-selfplay-reveal.json"
T1 = ROOT / "build/p0_3b_certified_win.exe"
FUSION = ROOT / "build/hb_fusion.exe"
LOCAL_LIBRARY = EVIDENCE / "bl_library.exe"
LIBRARY = LOCAL_LIBRARY if LOCAL_LIBRARY.is_file() else ROOT / "build/bl_library.exe"
J2 = ROOT / "build/j2_search_player.exe"
RECOUNT = ("recount-final-a.json", "recount-final-b.json")
SOURCES = ("human", "dark/t1", "reveal/t1", "d1")
J2_ROOTS = "cc7e01e3c38b257f9effded554eb6d2a481c6ddf10a799eecadfac3e3c5c82f5"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def invoke(binary, *args, code=0, expected=b"", env=None):
    run = subprocess.run([binary, *args], cwd=ROOT, capture_output=True, env=env)
    if run.returncode != code or expected not in run.stdout + run.stderr:
        raise ValueError("HB native fixture returned unexpected status or output")


def verify_config():
    ticket = json.loads((ROOT / "ops/tasks/hb-hindsight-labels.json").read_bytes())
    if ticket["design_rounds"] != 0 or ticket["promotion_allowed"]:
        raise ValueError("HB ticket configuration differs")
    for path in (HUMAN, RULES, REVEAL):
        profile = json.loads(path.read_bytes())["experimental"]
        if profile.get("marshal_death.reveal_flag") is not (path == REVEAL):
            raise ValueError("HB rule visibility differs")
    return [digest(path) for path in (HUMAN, RULES, REVEAL)]


def verify_recount(rules):
    first, second = (EVIDENCE / name for name in RECOUNT)
    if first.read_bytes() != second.read_bytes():
        raise ValueError("HB recounts are not byte-identical")
    packet = json.loads(first.read_bytes())
    if (packet["rules_sha256"] != rules or packet["executable_sha256"] != digest(LIBRARY) or
            packet["games"] != dict(human=913, dark=316, reveal=316, d1=200)):
        raise ValueError("HB recount seal differs")
    counts = {}
    for label in ("c2", "w1b"):
        counts[label] = {}
        for source, matrix in packet["matrices"][label].items():
            summary = packet["stats"][label][source]
            if len(matrix) != 9 or summary["roots"] != sum(matrix) or not summary["roots"]:
                raise ValueError("HB recount denominator differs")
            known = sum(matrix[i] for i in (0, 1, 3, 4, 6, 7))
            hits = sum(matrix[i] for i in (0, 3, 6))
            conservative = (hits + sum(matrix) - known) / sum(matrix)
            if (summary["hits"], summary["known"], summary["conservative"]) != (hits, known, conservative):
                raise ValueError("HB public error count differs from its matrix")
            counts[label][source] = hits
    return digest(first), {label: {source: hits[source] for source in SOURCES} for label, hits in counts.items()}


def verify_diagnostic():
    path = EVIDENCE / "j2-diagnostic.json"
    result = json.loads(path.read_bytes())
    if (set(result["groups"]) != {"human", "dark", "reveal"} or
            result["frozen_roots"] != sum(row["roots"] for row in result["groups"].values())):
        raise ValueError("HB diagnostic coverage differs")
    for group in result["groups"].values():
        if not (0 <= group["private_pv_differs"] <= group["same_view_pv"] <= group["comparable_pv"] <=
                group["multiworld"] <= group["engaged"] <= group["roots"] and
                0 <= group["pv_differs"] <= group["comparable_pv"] and
                0 <= group["best_differs"] <= group["multiworld"]):
            raise ValueError("HB diagnostic denominators differ")
    if (result["config_sha256"] != digest(EVIDENCE / "j2-search-config.txt") or
            result["root_sha256"] != J2_ROOTS or result["executable_sha256"] != digest(LIBRARY)):
        raise ValueError("HB diagnostic search configuration differs")
    return digest(path), result["frozen_roots"]


def verify():
    gates = {}
    evidence = {}
    try:
        rules = verify_config()
        gates["config"] = True
        for profile in (RULES, REVEAL):
            invoke(LIBRARY, "--fixtures", profile, expected=b"PASS HB C2/W1b")
            invoke(T1, "--live-fixtures", profile, expected=b"PASS T1 hidden swaps 16/16")
        j2_env = dict(os.environ, JUNQI_SEARCH_CONFIG=str(EVIDENCE / "j2-search-config.txt"))
        invoke(J2, RULES, expected=b"PASS hidden swaps 16/16", env=j2_env)
        gates["public_loss_fixtures"] = True
        gates["isolation"] = True
        invoke(FUSION, RULES, expected=b"PASS HB strategy-fusion")
        invoke(FUSION, RULES, expected=b"PASS HB partner-telepathy")
        invoke(FUSION, RULES, "fusion", code=1, expected=b"HB strategy-fusion hidden selector chose A")
        invoke(FUSION, RULES, "partner", code=1, expected=b"HB partner-telepathy hidden selector chose A")
        gates["fusion_and_deliberate_breaks"] = True
        evidence["recount_sha256"], evidence["provable_errors"] = verify_recount(rules)
        gates["byte_identical_recount"] = True
        evidence["j2_diagnostic_sha256"], evidence["j2_roots"] = verify_diagnostic()
        gates["j2_diagnostic"] = True
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps(dict(gates=gates, failure=type(error).__name__, **evidence), sort_keys=True))
        return 1
    print(json.dumps(dict(gates=gates, **evidence), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(verify())

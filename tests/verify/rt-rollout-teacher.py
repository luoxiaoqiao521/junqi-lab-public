"""Recheck the recorded RT cost, frozen inputs and panel gate summaries."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/rt"))
from paired import (
    CONFIG, EXE, PROFILES, WORK, digest, interim_dark, panel_manifest, panel_summary, records, validated_blocks,
    verify_assets,
)
from probe_report import estimate


def panel_results():
    freeze = WORK / "panel.json"
    if not freeze.is_file():
        return {}, None
    manifest = panel_manifest()
    if json.loads(freeze.read_bytes()) != manifest:
        raise RuntimeError("recorded RT panel provenance does not match")
    fingerprint = digest(freeze)
    worlds = json.loads(CONFIG.read_bytes())["worlds"]
    results = {}
    interim = None
    for companions in ("t1", "v3"):
        for profile in PROFILES:
            rows = records(WORK / f"{companions}-{profile}.jsonl")
            blocks = validated_blocks(rows, manifest["seeds"], companions, profile, fingerprint)
            if companions == "v3" and profile == "dark":
                interim = interim_dark(rows, manifest["seeds"], fingerprint, worlds)
            summary = panel_summary(blocks, worlds)
            if summary:
                results[f"{companions}-{profile}"] = summary
    return results, interim


def panel_gates(results):
    complete = {key: result for key, result in results.items() if result["blocks"] == 79}
    dark = complete.get("v3-dark")
    side = [complete.get(f"t1-{label}") for label in PROFILES]
    return dict(main_dark=dark["bootstrap95"][0] > 0 if dark else None,
                main_reveal_recorded="v3-reveal" in complete,
                side=all(result["point_estimate"] >= 0 for result in side) if all(side) else None,
                dark_fallback=dark["rt"]["empty"] / dark["rt"]["roots"] <= .05 if dark else None,
                fallback=all(r["rt"]["empty"] / r["rt"]["roots"] <= .05
                             for r in complete.values()) if len(complete) == 4 else None)


def isolation_gates(config_pick):
    path = WORK / "isolation.json"
    if not path.is_file():
        return dict(isolation=None, traps=None)
    receipt = json.loads(path.read_bytes())
    if receipt["config"] != config_pick or receipt["exe"] != digest(EXE):
        raise RuntimeError("stale RT isolation evidence")
    gates = receipt["gates"]
    return dict(isolation=gates["isolation_dark"] and gates["isolation_reveal"],
                traps=gates["strategy-fusion"] and gates["partner-telepathy"])


def unchanged_gate():
    path = WORK / "unchanged.json"
    if not path.exists():
        return None
    receipt = json.loads(path.read_bytes())
    log_dir = WORK.parent
    full = (log_dir / "check-full.log").read_text(encoding="utf-8")
    fast = (log_dir / "check-fast.log").read_text(encoding="utf-8")
    ladder = json.loads((log_dir / "check-ladder.log").read_text(encoding="utf-8").splitlines()[-1])
    return (all(receipt[key] for key in ("ladder_one", "ladder_two", "golden_c1", "fast", "full")) and
            "CHECK PASS elapsed_seconds=" in full and "CHECK PASS elapsed_seconds=" in fast and
            "golden_seed42_sha256=" in full and "PASS C1 decision audits byte-identical" in full and
            all(arm["wins"] == 6000 for arm in ladder["level1"].values()) and
            all(arm["wrong_choices"] == 0 and sum(arm["cases"].values()) == 10000
                for arm in ladder["level2"].values()))


def main():
    verify_assets()
    probe = estimate()
    config_pick = digest(CONFIG) if CONFIG.is_file() else None
    candidates = [item for item in probe["measurements"].values() if item["gates"] is not None]
    eligible = [item for item in candidates if all(item["gates"].values())]
    results, interim = panel_results()
    panel = panel_gates(results)
    isolation = isolation_gates(config_pick)
    dark = results.get("v3-dark")
    proofs = bool(config_pick and eligible and isolation["traps"] and dark and dark["blocks"] == 79 and
                  dark["rt"]["changed"])
    gates = dict(cost=bool(eligible), frozen_config=any(row["config_sha256"] == config_pick for row in eligible),
                 unchanged_player=unchanged_gate(), iteration_proofs=proofs, **isolation, **panel)
    print(json.dumps(dict(gates=gates, probe=probe, panel=results, interim=interim, frozen_config_sha256=config_pick),
                     sort_keys=True))
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    sys.exit(main())

"""Independently verify the regenerated panel and reproduce H2 measurements."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]

import t1_live_panel
from chain_h_t1_regenerate import PANEL_SHA, WORK, check_row, freeze_inputs, load_trace, trace_path
from chain_h_factors import KEYS, RESULTS, compare, engine_games, human_games
from frozen_gates import fixture_result, frozen_gates


def trace_manifest():
    executable, keys, expected = freeze_inputs()
    digest = sha256()
    plies, size = Counter(), 0
    expected_paths = set()
    for profile, seed, focal in keys:
        path = trace_path(profile, seed, focal)
        expected_paths.add(path)
        row = load_trace(path)
        check_row(row, expected[profile, seed, focal])
        plies[profile] += row["plies"]
        raw = path.read_bytes()
        size += len(raw)
        digest.update(sha256(raw).digest())
    actual = set((WORK / "traces").glob("*.jsonl.gz"))
    return dict(legs=len(keys), plies=plies, bytes=size, trace_sha256=digest.hexdigest(),
                referee_sha256=sha256(executable.read_bytes()).hexdigest(), exact_leg_set=expected_paths==actual)


def synthetic_leg(_, __, seed, focal, policy, *args, keep_events, **kwargs):
    row = dict(type="end", result=3, end_reason="fixture", first=0, seed=seed, focal=focal,
               opening="fixture", plies=1, decisions=[int(seat==focal) for seat in range(4)],
               policy=policy, live_audit=dict(violations=0, decisions=1, rank_checks=1, ns=[[1, 1]]))
    if keep_events:
        row["events"] = [[1, focal, 0, 1, 0, 0, 0, 0]]
    return row


def driver_traces():
    profile, seed = "dark", 9
    baseline = {(profile, seed, seat): synthetic_leg(None, None, seed, seat, "fixture", keep_events=False)
                for seat in range(4)}
    with TemporaryDirectory(prefix="junqi-traces-") as folder:
        work = Path(folder)
        exe = work / "fixture.exe"
        with patch.object(t1_live_panel, "WORK", work), patch.object(t1_live_panel, "play", synthetic_leg):
            t1_live_panel.block(profile, seed, exe, baseline)
        traces = list((work / "traces").glob("*.jsonl.gz"))
        receipts = list(work.glob("*.json"))
        return (len(traces) == len(receipts) == 8 and
                all(load_trace(path)["plies"] == 1 for path in traces) and
                not any("events" in json.loads(path.read_bytes()) for path in receipts))


def changed_settlement_rejected():
    expected = synthetic_leg(None, None, 9, 0, "flag-route-belief", keep_events=True)
    expected.update(profile="dark", arm="belief")
    check_row(expected, expected)
    for changed in (dict(expected, result=1), dict(expected, events=[[2, 0, 0, 1, 0, 0, 0, 0]])):
        try:
            check_row(changed, expected)
        except ValueError:
            continue
        return False
    return True


def check_metrics():
    actual = compare(list(human_games()) + list(engine_games(required=True)))
    saved = json.loads(RESULTS.read_bytes())
    gates = {
        "native_factor_rerun": actual == {key: saved[key] for key in actual},
        "both_iteration_profiles": actual["counts"]["dark"] == actual["counts"]["reveal"] == 316 and
                                   actual["layout_families"]["dark"] == actual["layout_families"]["reveal"] == 79 and
                                   actual["counts"]["human"] > 0,
        "measurable_factors": all(actual["rates"][key]["human"]["chances"] > 0 and
                                  actual["rates"][key]["reveal"]["chances"] > 0 for key in KEYS),
        "retained_missing_value": actual["rates"]["counterfactual_value"]["human"]["rate"] is None and
                                  actual["rates"]["counterfactual_value"]["reveal"]["rate"] is None,
        "formation_by_orientation": all(
            all(sum(cell[field] for cell in sides.values()) == actual["rates"]["formation"][group][field]
                for field in ("hits", "chances")) for group, sides in actual["formation_orientation"].items()),
    }
    return actual, gates


def main():
    started = perf_counter()
    traces = trace_manifest()
    seal = json.loads((WORK / "aggregate.json").read_bytes())
    factors, gates = check_metrics()
    gates.update(trace_gate=(traces["legs"] == 632 and traces["exact_leg_set"] and
                             traces["trace_sha256"] == seal["trace_sha256"] and traces["bytes"] == seal["bytes"] and
                             traces["referee_sha256"] == seal["referee_sha256"]),
                 no_new_evaluation_games=seal["new_evaluation_games"] == 0,
                 changed_settlement_rejected=changed_settlement_rejected(),
                 t1_driver=driver_traces())
    for label, filename in t1_live_panel.PROFILES.items():
        fixture = fixture_result("p0_3b_certified_win.exe", "--live-fixtures", ROOT / "config" / filename)
        gates[f"isolation_{label}"] = (fixture["pass"] and "T1 hidden swaps 16/16" in fixture["output"] and
                                       "truth-injecting controls 16/16" in fixture["output"])
    frozen = frozen_gates()
    gates.update({name: result["pass"] for name, result in frozen.items()})
    gates["frozen_count"] = len(frozen) == 11
    print(json.dumps(dict(gates=gates, trace_manifest=traces, panel_sha256=PANEL_SHA,
                          factors=factors, seconds=perf_counter()-started), sort_keys=True))
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

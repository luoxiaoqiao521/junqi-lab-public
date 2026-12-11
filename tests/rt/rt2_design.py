"""Recompute and freeze RT2's study design from the off-panel games."""

import json
from math import isclose

from clockwise_probe import (
    FROZEN_RT, MAIN_SEED_START, PROFILE, PROBE_SEEDS, RULES, ROOT, WORK, configure, inputs, plan, rt,
)
from t0_power import half_width, minimum_blocks, power

CONFIG = ROOT / "config/rt2-clockwise-power.json"
MAX_LOCK_HOURS = 8
MAX_EMPTY = .05
PILOT_BUDGET_HOURS = 2


def read(path):
    return json.loads(path.read_bytes())


def probe_evidence():
    freeze = WORK / "probe-inputs.json"
    configure()
    if read(freeze) != inputs():
        raise ValueError("recorded probe inputs differ from the current tools or assets")
    fingerprint = rt.digest(freeze)
    rows = rt.records(WORK / "probe-games.jsonl")
    blocks = rt.validated_blocks(rows, PROBE_SEEDS, "v3", PROFILE, fingerprint)
    shadow = rt.records(WORK / "probe-prefix.jsonl")
    keys = {(seed, seat, rt.TEACHER) for seed in PROBE_SEEDS for seat in range(4)}
    if len(blocks) != len(PROBE_SEEDS) or len({block[0]["opening"] for block in blocks}) != len(PROBE_SEEDS):
        raise ValueError("probe did not cover six independent four-seat layouts")
    if shadow.keys() != keys:
        raise ValueError("prefix probe did not cover each seat for every layout")
    roots = []
    for (seed, seat, _), prefix in shadow.items():
        base = rows[seed, seat, rt.STUDENT]
        if (prefix["evidence_sha256"] != fingerprint or prefix["companions"] != "v3-prefix" or
                prefix["profile"] != PROFILE or prefix["events_sha256"] != base["events_sha256"] or
                not prefix["rt"] or any(r["actor"] != seat or not 0 <= r["ply"] < 80 for r in prefix["rt"])):
            raise ValueError("invalid clockwise prefix evidence")
        roots.extend(prefix["rt"])
    return plan(blocks, roots)


def freeze_design():
    measured = probe_evidence()
    observed = read(WORK / "probe-summary.json")
    if any(observed[key] != (list(value) if key == "probe_seeds" else value) for key, value in measured.items()):
        raise ValueError("recomputed probe differs from the recorded summary")
    return dict(schema="rt2-clockwise-power-v1", rules_profile="cw", operator_sha256=FROZEN_RT,
                frozen_v3_sha256=rt.V3, c3_sha256=rt.PRIOR_HASH, rules_sha256=rt.digest(ROOT / "config" / RULES),
                power={key: measured[key] for key in ("delta", "alpha", "target_power", "block_sd",
                                                      "required_blocks", "blocks", "planned_power", "interim_blocks")},
                lock=dict(max_hours=MAX_LOCK_HOURS, lanes=rt.LANES, estimated_hours=measured["main_lock_hours"],
                          seconds_per_game=measured["seconds_per_game"]),
                probe=dict(seeds=list(PROBE_SEEDS), prefix_plies=80, changed=measured["prefix"]["changed"],
                           empty=measured["prefix"]["empty"], roots=measured["prefix"]["roots"]),
                seeds=dict(start=MAIN_SEED_START, max_blocks=320),
                evidence_sha256={name: rt.digest(WORK / name) for name in (
                    "orientation.json", "seed-reserve.json", "probe-inputs.json", "probe-summary.json",
                    "probe-games.jsonl", "probe-prefix.jsonl")})


def method_a(design):
    planning = design["power"]
    sd = planning["block_sd"]
    hours_per_block = design["lock"]["estimated_hours"] / planning["blocks"]
    budget_n = int(PILOT_BUDGET_HOURS / hours_per_block)
    gain_n = planning["required_blocks"]
    near_zero_n = minimum_blocks(sd, width=planning["delta"] / 2)
    result = read(WORK / "probe-summary.json")["paired"]
    return dict(point_estimate=result["point_estimate"], pilot_bootstrap95=result["bootstrap95"],
                pilot_blocks=result["blocks"], budget_hours=PILOT_BUDGET_HOURS,
                budget_blocks=budget_n, budget_games=8 * budget_n,
                budget_half_width=half_width(budget_n, sd),
                budget_power_at_delta=power(budget_n, planning["delta"] * budget_n ** .5 / sd),
                gain_blocks=gain_n, gain_games=8 * gain_n, gain_hours=gain_n * hours_per_block,
                centered_equivalence_blocks=near_zero_n, centered_equivalence_games=8 * near_zero_n,
                centered_equivalence_hours=near_zero_n * hours_per_block)


def preflight_gates(design):
    orientation = read(WORK / "orientation.json")
    reserve = read(WORK / "seed-reserve.json")
    seeds, probe = design["seeds"], design["probe"]
    paired_summary = read(WORK / "probe-summary.json")["paired"]["rt"]
    return dict(prior_orientation=orientation["prior"]["sha256"] == design["c3_sha256"] and
                orientation["rules"]["cw"] == design["rules_sha256"] and
                orientation["native_mirror_sha256"] == rt.digest(WORK / "cw_mirror.exe") and
                orientation["prior"]["slots"] == 25 and orientation["prior"]["swapped_pairs"] == 10 and
                orientation["prior"]["asymmetric_slots"] == 20 and
                isclose(orientation["prior"]["empirical_tv_max"], .103977),
                seed_reservation=reserve["inspected_blobs"] > 0 and
                reserve["windows"] == {"probe": [probe["seeds"][0], probe["seeds"][-1]],
                                       "panel": [seeds["start"], seeds["start"] + seeds["max_blocks"] - 1]},
                lock_budget=design["lock"]["estimated_hours"] <= MAX_LOCK_HOURS,
                prefix_fallback=probe["empty"] / probe["roots"] <= MAX_EMPTY,
                probe_game_fallback=paired_summary["empty"] / paired_summary["roots"] <= MAX_EMPTY)


if __name__ == "__main__":
    rt.verify_assets()
    design = freeze_design()
    gates = preflight_gates(design)
    print(json.dumps(dict(gates=gates, design=design, method_a=method_a(design)), sort_keys=True))
    if not all(gates.values()):
        raise SystemExit(1)
    with CONFIG.open("x", encoding="ascii") as target:
        target.write(json.dumps(design, indent=2) + "\n")

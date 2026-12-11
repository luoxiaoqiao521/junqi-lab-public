"""Recompute the NB receipt from the recorded layout and game evidence."""

from collections import Counter
from hashlib import sha256
from math import comb, isclose, sqrt
from statistics import mean, stdev
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nb"))
from run import PROFILES, ROOT, WORK, config, inputs, read, rt, trial
from rt2_screen_stats import FIELDS, paired_points, projections
from rt2_variant_stats import boot


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rows(segment, plan):
    directory = WORK / segment
    manifest = directory / "inputs.json"
    evidence = directory / "runs.jsonl"
    timing = read(directory / "timing.json")
    fingerprint = rt.digest(manifest)
    measured = inputs(segment)
    measured["files"]["build/junqi.exe"] = rt.digest(WORK / "junqi-measured.exe")
    require(read(manifest) == measured, f"{segment}: input fingerprints differ")
    require(0 < timing["seconds"] <= plan["seconds_per_segment"], f"{segment}: compute budget exceeded")
    require(timing["evidence_sha256"] == fingerprint and timing["runs_sha256"] == rt.digest(evidence),
            f"{segment}: evidence manifest differs")
    records = list(map(json.loads, evidence.read_bytes().splitlines()))
    require(len(records) == timing["count"] and all(r["evidence_sha256"] == fingerprint for r in records),
            f"{segment}: evidence grid differs")
    return records, timing


def branch_key(row):
    return tuple(row[field] for field in FIELDS)


def semantic_hash(records):
    return sha256(json.dumps(records, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def stable_screen_rows(records):
    # Hash choices and trajectories independently of timing and process scheduling.
    shadow_fields = ("ply", "actor", "old", "new", "old_type", "new_type")
    branch_fields = (*FIELDS, "events_sha256", "opening", "first", "result", "end_reason", "reply")
    for row in records:
        shadows = [[g["focal"], g["events_sha256"], [[r[f] for f in shadow_fields] for r in g["rt"]]]
                   for name in ("shadow", "control") for g in row[name]]
        branches = [[g[f] for f in branch_fields] for name in ("branches", "control_branches") for g in row[name]]
        yield [row["seed"], shadows, branches]


def verify_shadows(games, seed):
    require(sorted((r["seed"], r["focal"]) for r in games) == [(seed, seat) for seat in range(4)],
            "missing focal seat")
    require(len({(r["opening"], r["first"], r["events_sha256"]) for r in games}) == 1,
            "native v3 layout or shadow trajectory differs across focal seats")
    require(all(r["companions"] == "v3-native" and r["profile"] == "dark-cw"
                and len(r["events"]) == r["plies"] for r in games), "wrong shadow policy or profile")
    return {(seed, g["focal"]): g for g in games}


def check_branches(pairs, points, shadows, repeats):
    require(set(pairs) == {(*p, repeat, arm) for p in points for repeat in range(repeats)
                          for arm in ("old", "new")}, "paired branch grid mismatch")
    for (_, _, ply, _, arm), row in pairs.items():
        shadow = shadows[row["seed"], row["focal"]]
        require(row["companions"] == "v3-native" and row["plies"] > ply
                and (row["opening"], row["first"]) == (shadow["opening"], shadow["first"])
                and len(row["events_sha256"]) == 64 and row["arm"] == arm, "paired branch provenance differs")
    for point in points:
        for arm in ("old", "new"):
            require(len({pairs[*point, i, arm]["events_sha256"] for i in range(repeats)}) == 1,
                    "a native v3 branch changed trajectory across repeat streams")


def check_zero(record, shadows):
    zero = verify_shadows(record["control"], record["seed"])
    require(all(g["events_sha256"] == shadows[game_key]["events_sha256"] for game_key, g in zero.items()),
            "zero shadow changed native trajectory")
    require(not trial.follow.changed(zero), "same native policies diverged")
    points = {(*game_key, g["rt"][0]["ply"]): g["rt"][0] for game_key, g in zero.items() if g["rt"]}
    pairs = {branch_key(r): r for r in record["control_branches"]}
    require(points and len(pairs) == len(record["control_branches"]), "zero branch evidence missing or duplicated")
    check_branches(pairs, points, zero, 1)
    for point in points:
        old, new = [pairs[*point, 0, arm] for arm in ("old", "new")]
        require(all(old[f] == new[f] for f in ("events_sha256", "result", "plies", "reply", "end_reason")),
                "identical forced moves produced different paired outcomes")
    return len(points), sum(len(g["rt"]) for g in zero.values())


def screen(plan):
    records, timing = rows("screen", plan)
    spec = plan["screen"]
    n_layouts = len(records)
    require(spec["control_layouts"] <= n_layouts <= spec["layouts"], "not enough complete layouts")
    seeds = [r["seed"] for r in records]
    require(seeds == list(range(spec["first_seed"], spec["first_seed"] + n_layouts)), "screen seeds differ")
    layout_points, openings = [], set()
    zero_pairs = zero_roots = root_count = continuations = truncations = 0
    reply_tags = Counter()
    for record in records:
        shadows = verify_shadows(record["shadow"], record["seed"])
        opening = record["shadow"][0]["opening"]
        require(opening not in openings, "repeated screen layout")
        openings.add(opening)
        points = trial.follow.changed(shadows)
        pairs = {branch_key(r): r for r in record["branches"]}
        require(len(pairs) == len(record["branches"]), "duplicate paired branch")
        check_branches(pairs, points, shadows, spec["repeats"])
        paired = paired_points(pairs)
        layout_points.append([tuple(map(mean, zip(*repeats, strict=True))) for repeats in paired.values()])
        root_count += sum(len(game["rt"]) for game in shadows.values())
        continuations += len(pairs)
        truncations += sum(row["result"] == 4 for row in pairs.values())
        reply_tags.update(row["reply"] for row in pairs.values())
        if len(layout_points) <= spec["control_layouts"]:
            count, roots = check_zero(record, shadows)
            zero_pairs += count
            zero_roots += roots
        else:
            require(not record["control"] and not record["control_branches"], "unregistered control layout")
    all_points = [point for group in layout_points for point in group]
    require(sum(bool(group) for group in layout_points) >= 2, "insufficient independent layouts with points")
    bounds = list(map(mean, zip(*all_points, strict=True)))
    n = len(all_points)
    timing_sum = sum(row["seconds"] for row in records)
    wall = sum(row["treatment_seconds"] for row in records)
    require(0 < wall <= timing_sum <= timing["seconds"], "screen timing rows are inconsistent")
    block_sd = max(stdev((sum(point[end] for point in group)-bounds[end]*len(group))*n_layouts/n
                         for group in layout_points) for end in range(2))
    stats = dict(points=n, blocks=n_layouts, bounds=bounds, ratio_block_sd=block_sd,
                 sd_per_point=max(map(stdev, zip(*all_points, strict=True))))
    budget = projections(stats, wall, "fresh", n/(4*n_layouts))
    width = budget[15]["half_width_per_move"]
    clear, broad = spec["point_targets_pp"]
    recommendation = ("usable at 2 pp" if width is not None and width*100 <= clear
                      else "only for large effects" if width is not None and width*100 <= broad
                      else "use more independent layouts or more time")
    return dict(stats, decision_roots=root_count, continuations=continuations, truncations=truncations,
                reply_tags=dict(reply_tags), exact_zero=0, zero_pairs=zero_pairs, zero_roots=zero_roots,
                seconds=timing["seconds"], treatment_seconds=wall, seconds_per_point=wall/n, budgets=budget,
                evidence_sha256=timing["evidence_sha256"], runs_sha256=timing["runs_sha256"],
                semantic_sha256=semantic_hash(list(stable_screen_rows(records))),
                recommendation=recommendation)


def exact_interval(events, samples, alpha):
    """Two-sided Clopper–Pearson interval, including zero-event samples."""
    if not samples:
        return None

    def solve(k, probability):
        low, high = 0., 1.
        weights = [comb(samples, i) for i in range(k + 1)]
        for _ in range(45):
            p = (low + high) / 2
            cdf = sum(w*p**i*(1-p)**(samples-i) for i, w in enumerate(weights))
            if cdf > probability:
                low = p
            else:
                high = p
        return (low + high) / 2

    return [0. if events == 0 else solve(events-1, 1-alpha/2),
            1. if events == samples else solve(events, alpha/2)]


def outcome(rows, alpha, bucket=None):
    by_game = [[0]*9 for _ in rows]
    for row, total in zip(rows, by_game, strict=True):
        bands = row["buckets"] if bucket is None else row["buckets"][bucket:bucket+1]
        for band in bands:
            for field, value in enumerate(band):
                total[field] += value
    roots, public, proven, eligible, missed, root_unknown, public_unknown, move_unknown, nodes = map(
        sum, zip(*by_game, strict=True))
    confirmed = sum(r[4]>0 for r in by_game)
    unproven = sum(r[4]+r[7]>0 for r in by_game)
    possible = sum(r[4]+r[6]+r[7]>0 for r in by_game)
    # Roots within the same game are correlated. Keep them in a single bootstrap block.
    blocks = [(row["seed"], r[4]/r[0], (r[4]+r[6]+r[7])/r[0], r[0])
              for row, r in zip(rows, by_game, strict=True) if r[0]]
    root_bounds = boot(blocks, [r["seed"] for r in rows], alpha, ratio=True)["interval"]
    formula = [(row["seed"], (r[4]+r[7])/r[0], (r[4]+r[7])/r[0], r[0])
               for row, r in zip(rows, by_game, strict=True) if r[0]]
    unproven_bounds = boot(formula, [r["seed"] for r in rows], alpha, ratio=True)["interval"]
    return dict(games=len(rows), games_reaching_bucket=sum(r[0]>0 for r in by_game),
                roots=roots, public_flags=public, proven=proven, eligible=eligible, missed=missed,
                root_unknown=root_unknown, public_root_unknown=public_unknown, played_unknown=move_unknown,
                nodes=nodes, roots_share=missed/roots,
                chosen_unproven_roots=missed+move_unknown,
                chosen_unproven_roots_share=(missed+move_unknown)/roots,
                chosen_unproven_roots_interval=unproven_bounds,
                chosen_unproven_games=unproven, chosen_unproven_games_share=unproven/len(rows),
                chosen_unproven_games_interval=exact_interval(unproven, len(rows), alpha),
                roots_possible_share=(missed+public_unknown+move_unknown)/roots,
                roots_interval_with_unresolved=root_bounds,
                missed_games=confirmed, games_share=confirmed/len(rows),
                games_interval=exact_interval(confirmed, len(rows), alpha),
                possible_games=possible, possible_games_interval=exact_interval(possible, len(rows), alpha))


def diagnostic(plan):
    records, timing = rows("diagnostic", plan)
    spec = plan["diagnostic"]
    matches = {(r["profile"], r["seed"]): r for r in records}
    expected = {(p, spec[f"{p}_first_seed"]+i) for p in PROFILES for i in range(spec["games_per_profile"])}
    require(set(matches) <= expected and len(matches) == len(records), "diagnostic seed grid differs")
    require(len({r["opening"] for r in records}) == len(records), "repeated diagnostic layout")
    size = spec["ply_bucket"]
    for row in records:
        plies = row["plies"]
        require(plies > 0 and row["result"] in (1, 2, 3, 4), "invalid result")
        require(len(row["buckets"]) == (plies + size - 1)//size, "invalid ply bucket count")
        for i, bucket in enumerate(row["buckets"]):
            roots, public, proven, eligible, missed, unknown, public_unknown, move_unknown, nodes = bucket
            require(all(type(x) is int and x >= 0 for x in bucket)
                    and roots == min(size, plies-i*size) and 0 <= public <= roots
                    and proven+unknown <= roots and eligible <= min(public, proven)
                    and missed+move_unknown <= eligible and public_unknown <= min(public-eligible, unknown)
                    and roots <= nodes <= (roots+eligible)*spec["nodes"], "diagnostic count invariant failed")
    require(records, "no completed diagnostic games")
    alpha = spec["alpha"]
    require(isclose(exact_interval(0, 200, .05)[1], 1-.025**(1/200)), "zero-event interval failed")
    ordered = [matches[key] for key in sorted(matches)]
    grouped = {"all": ordered, **{p: [r for r in ordered if r["profile"] == p] for p in PROFILES}}
    matrix = {}
    for profile, games in grouped.items():
        if games:
            matrix[profile] = dict(overall=outcome(games, alpha),
                                   truncations=sum(r["result"] == 4 for r in games),
                                   by_ply={f"{i*size}-{(i+1)*size-1}": outcome(games, alpha, i)
                                           for i in range(max(len(r["buckets"]) for r in games))})
    overall = matrix["all"]["overall"]
    threshold = spec["game_rate_threshold"]
    complete = set(matches) == expected
    recommendation = "defer the prover"
    if complete and overall["games_interval"][0] > threshold:
        recommendation = "measure an observation-only prover prototype"
    elif complete and overall["possible_games_interval"][1] < threshold:
        recommendation = "do not build a four-dark prover"
    return dict(profiles=matrix, complete=complete, seconds=timing["seconds"],
                evidence_sha256=timing["evidence_sha256"], runs_sha256=timing["runs_sha256"],
                semantic_sha256=semantic_hash([{k: v for k, v in r.items() if k != "evidence_sha256"}
                                               for r in ordered]),
                recommendation=recommendation)


def checks(_plan):
    full = WORK / "check-full.log"
    fast = WORK / "check-fast.log"
    for path in (full, fast):
        log = path.read_text(encoding="utf-8-sig")
        require("PASS task scope nb-native-baseline" in log and "CHECK PASS elapsed_seconds=" in log
                and "Traceback" not in log, f"{path.name}: check did not pass")
    golden = ROOT.joinpath("tests/golden_seed42.sha256").read_text().strip()
    baseline = rt.digest(ROOT / "docs/review_inputs/c1-audit-baseline.jsonl")
    log = full.read_text(encoding="utf-8-sig")
    require(f"golden_seed42_sha256={golden}" in log and
            f"PASS C1 decision audits byte-identical policies=4 games=240 sha256={baseline}" in log,
            "full check lacks byte-identical golden or C1 evidence")
    return dict(golden_sha256=golden, c1_sha256=baseline,
                logs={p.name: rt.digest(p) for p in (full, fast)})


def preflight(plan):
    windows = read(WORK / "seed-preflight.log")
    screen = plan["screen"]
    diag = plan["diagnostic"]
    expected = {"screen": [screen["first_seed"], screen["first_seed"] + screen["layouts"] - 1]}
    for name, (rules, observation) in PROFILES.items():
        start = diag[f"{name}_first_seed"]
        expected[name] = [start, start + diag["games_per_profile"] - 1]
        settings = read(ROOT / "config" / rules)["experimental"]
        visibility = read(ROOT / "config" / observation)
        require(settings["turn.order"] == "cw" and settings["marshal_death.reveal_flag"] == (name == "reveal")
                and visibility["ally_visibility"] == "none" and visibility["own_identity_visible"]
                and not visibility["enemy_identity_visible"] and visibility["collision"] == "result_only",
                "profile does not match the four-dark native seat inputs")
    require(windows["windows"] == expected and windows["overlap"] is False and windows["blobs"] > 0,
            "new seed windows were not verified")
    require(all(a[1] < b[0] for a, b in zip(sorted(expected.values()), sorted(expected.values())[1:])),
            "screen and diagnostic windows overlap")
    rt.verify_assets()
    return windows


def main():
    plan = config()
    result, gates = {}, {}
    for name, score in (("preflight", preflight), ("screen", screen), ("diagnostic", diagnostic), ("checks", checks)):
        try:
            result[name] = score(plan)
            gates[name] = result[name].get("complete", True)
        except (ValueError, KeyError, OSError, TypeError) as error:
            gates[name] = False
            result[name] = {"error": str(error)}
    print(json.dumps(dict(result, gates=gates), allow_nan=False))
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

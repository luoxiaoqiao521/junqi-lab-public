"""Measure the fixed three-arm panel against three frozen v3 seats."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from statistics import mean, variance
from time import perf_counter

from c2_paired_evidence import PLAYER, PROFILES, ROOT, SEEDS, V3, build, digest, labels, paired_interval, play, save
from p0_3_conversion import describe

WORK = ROOT / "build/p0-3c-certified-paired"
C4A = ROOT / "build/c4a-prior-and-cost/pairs"
PRIOR = ROOT / "data/derived/c3-human-layout-prior/marginal.json"
PRIOR_HASH = "98fa59622f21b7a6d180aa8b6e7df07aad535c8b0e9b87ee254527cb0aa8ffbf"
ARMS = {"A": "flag-route", "B": "flag-route-evidence", "C": "flag-route-certified"}
CONTRASTS = ("C-B", "B-A", "C-A")
MILESTONES = ("first_w1", "first_w2", "first_ge5", "first_w3_entry_ge5")
QUANTILES = {"min": 0, "p25": .25, "p50": .5, "p75": .75, "p90": .9, "max": 1}


def validate_row(row, profile, seed, focal, arm):
    if (row["profile"], row["seed"], row["focal"], row["arm"], row["policy"]) != (
            profile, seed, focal, arm, ARMS[arm]):
        raise ValueError("cached episode does not match the plan")
    windows = row["windows"]
    if not 1 <= row["plies"] <= 400 or sum(row["decisions"]) != row["plies"]:
        raise ValueError("invalid ply accounting")
    if windows["chosen_w1"] + len(windows["missed"]) != windows["w1_roots"]:
        raise ValueError("W1 selected and missed counts do not partition the roots")
    if not (windows["certified"] <= windows["chosen_w1"] <= windows["w1_roots"] <= row["decisions"][focal]):
        raise ValueError("W1 count exceeds its denominator")
    if (windows["first_w1"] >= 0) != bool(windows["w1_roots"]):
        raise ValueError("W1 hit game and root count disagree")
    if any(not -1 <= windows[key] < row["plies"] for key in MILESTONES):
        raise ValueError("window must precede a recorded move")
    if row["end_reason"] == "no_progress_draw" and labels(row)[0] != "draw":
        raise ValueError("quiet draw was not a natural draw")


def compare_c4a(row, profile, seed, focal):
    historical = json.loads((C4A / f"{profile}-{seed}-{focal}-A10.json").read_bytes())
    keys = ["opening", "first", "seed", "focal"]
    if row["arm"] == "B":
        keys += ["result", "end_reason", "plies", "decisions"]
    if any(row[key] != historical[key] for key in keys):
        raise ValueError("paired setup or the measured B leg differs from C4a A10")


def read_block(profile, seed, exe, execute):
    arms = list(ARMS)
    block = []
    rules = ROOT / "config" / PROFILES[profile]
    for focal in range(4):
        offset = (seed + focal) % len(arms)
        for arm in arms[offset:] + arms[:offset]:
            path = WORK / f"{profile}-{seed}-{focal}-{arm}.json"
            fault = path.with_suffix(".fault.json")
            if execute and not path.exists():
                if fault.exists():
                    raise RuntimeError(f"unresolved technical failure at {profile}/{seed}/{focal}/{arm}")
                try:
                    row = play(exe, rules, seed, focal, ARMS[arm], WORK,
                               PRIOR if arm in ("B", "C") else None, windows=True)
                    row.update(profile=profile, arm=arm)
                    validate_row(row, profile, seed, focal, arm)
                    compare_c4a(row, profile, seed, focal)
                except Exception as error:
                    save(fault, dict(type=type(error).__name__, reason=str(error)))
                    raise
                save(path, row)
            if path.exists():
                row = json.loads(path.read_bytes())
                validate_row(row, profile, seed, focal, arm)
                compare_c4a(row, profile, seed, focal)
                block.append(row)
    if len({(row["opening"], row["first"]) for row in block}) > 1:
        raise ValueError("layout and first seat differ within the paired block")
    return block


def score_bounds(rows):
    scores = [labels(row) for row in rows]
    return [mean(score[i] for score in scores) for i in (1, 2)]


def arm_summary(rows):
    windows = [row["windows"] for row in rows]
    lengths = sorted(row["plies"] for row in rows)
    quiet = sum(row["end_reason"] == "no_progress_draw" for row in rows)
    timing = {name: sorted(win[name] for win in windows if win[name] >= 0) for name in MILESTONES}
    return dict(
        n=len(rows), counts=dict(Counter(labels(row)[0] for row in rows)), bounds=score_bounds(rows),
        quiet_draws=quiet, quiet_fraction=quiet/len(rows), beyond_140=sum(n>140 for n in lengths),
        plies=describe(lengths, QUANTILES),
        focal_turns=sum(row["decisions"][row["focal"]] for row in rows),
        w1_roots=sum(win["w1_roots"] for win in windows), w1_games=len(timing["first_w1"]),
        chosen_w1=sum(win["chosen_w1"] for win in windows),
        w1_flag_roots=sum(win["w1_flag_roots"] for win in windows),
        certified=sum(win["certified"] for win in windows),
        missed=[dict(seed=row["seed"], focal=row["focal"], ply=ply, flag=bool(flag))
                for row in rows for ply, flag in row["windows"]["missed"]],
        milestones={key: dict(n=len(values), distribution=describe(values, QUANTILES))
                    for key, values in timing.items()},
    )


def analyze(blocks):
    if not blocks:
        return None
    by_arm = {arm: [row for block in blocks for row in block if row["arm"] == arm] for arm in ARMS}
    block_scores = [{arm: score_bounds([r for r in block if r["arm"] == arm]) for arm in ARMS}
                    for block in blocks]
    effects = {}
    for name in CONTRASTS:
        new, old = name.split("-")
        lows = [scores[new][0] - scores[old][1] for scores in block_scores]
        highs = [scores[new][1] - scores[old][0] for scores in block_scores]
        effects[name] = dict(bounds=[mean(lows), mean(highs)],
                             interval=[paired_interval(lows)[0], paired_interval(highs)[1]],
                             block_bounds=list(zip(lows, highs, strict=True)),
                             block_variance=[variance(v) if len(v)>1 else None for v in (lows, highs)])
    return dict(arms={arm: arm_summary(rows) for arm, rows in by_arm.items()}, effects=effects)


def profile_summary(profile, exe):
    panels = [read_block(profile, seed, exe, False) for seed in SEEDS]
    complete = [block for block in panels if len(block) == 12]
    if len({b[0]["opening"] for b in complete}) != len(complete):
        raise ValueError("the planned layout blocks contain duplicate fingerprints")
    result = dict(planned_blocks=len(SEEDS), completed_blocks=len(complete),
                  partial_games=sum(len(b) for b in panels if len(b) != 12),
                  technical=len(list(WORK.glob(f"{profile}-*.fault.json"))),
                  result=analyze(complete))
    return result, [row for block in panels for row in block]


def freeze(profiles, summarize):
    if digest(PLAYER) != V3 or digest(PRIOR) != PRIOR_HASH:
        raise ValueError("frozen v3 or C4a prior fingerprint differs")
    historical = json.loads((C4A/"plan.json").read_bytes())
    rules = {p: digest(ROOT/"config"/PROFILES[p]) for p in profiles}
    if list(SEEDS) != historical["seeds"] or any(sha != historical["rules"][p] for p, sha in rules.items()):
        raise ValueError("rules or seeds differ from the C4a contract")
    contract = dict(profiles=list(profiles), arms=ARMS, seeds=list(SEEDS), seats=list(range(4)),
                    cap=400, v3=V3, prior=PRIOR_HASH, rules=rules,
                    sources={p: digest(ROOT/p) for p in (
                        "tests/p0_3c_certified_paired.py", "tests/c2_paired_evidence.py",
                        "tests/c2_evidence_match.cpp", "tests/p0_3_windows.h")})
    manifest = WORK / "plan.json"
    exe = WORK / "c2_evidence_match.exe"
    if manifest.exists():
        if json.loads(manifest.read_bytes()) != dict(contract, binary=digest(exe)):
            raise ValueError("sealed run manifest differs")
    elif summarize:
        raise ValueError("there is no sealed run")
    else:
        exe = build(WORK)
        save(manifest, dict(contract, binary=digest(exe)))
    return exe


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--reveal", action="store_true")
    parser.add_argument("--summarize", action="store_true")
    args = parser.parse_args()
    profiles = ("dark", "reveal") if args.reveal else ("dark",)
    WORK.mkdir(parents=True, exist_ok=True)
    exe = freeze(profiles, args.summarize)
    if not args.summarize:
        for profile in profiles:
            start = perf_counter()
            for number, seed in enumerate(SEEDS, 1):
                read_block(profile, seed, exe, True)
                print(f"{profile} block {number}/{len(SEEDS)}", flush=True)
            save(WORK/f"{profile}-timing.json", dict(seconds=perf_counter()-start))
    results, rows = {}, []
    for profile in profiles:
        results[profile], games = profile_summary(profile, exe)
        rows.extend(games)
    save(WORK/"summary.json", results)
    payload = "".join(json.dumps({k: v for k, v in r.items() if k != "seconds"},
                                 sort_keys=True, separators=(",", ":")) + "\n" for r in rows)
    (WORK/"games.jsonl").write_bytes(payload.encode("utf-8"))
    if any(result["technical"] for result in results.values()):
        raise SystemExit("technical faults recorded")


if __name__ == "__main__":
    main()

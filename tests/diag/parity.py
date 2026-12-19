"""Compare the archived DG1 controls to a build on fixed development inputs. Aggregate output only."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path


def invoke(base, assets, exe, args, **overrides):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("CAND_", "VOI_", "HV3_", "OPT_", "KNOWN_WIDTH", "NODE_SCALE",
                                        "NO_REFINE", "BELIEF_TAU", "READER_PUB", "THREAT_EXT", "RISK",
                                        "INFO", "TIE_", "CONCEAL_K", "ANTI_", "FOCUS_K"))}
    cmd = [base / f"{exe}.exe", *map(str, args)]
    output = subprocess.run(cmd, cwd=assets, env={**env, **overrides}, capture_output=True, timeout=900)
    if output.returncode or not output.stdout:
        raise ValueError(f"{exe} failed or empty, exit {output.returncode}")
    return output.stdout.splitlines()


def mine(lines):
    rows = [list(map(float, line.split())) for line in lines]
    if any(len(r) != 20 for r in rows):
        raise ValueError("unexpected archive mine schema")
    eligible = [r for r in rows if r[5] or r[6] == r[7]]
    big = [r for r in eligible if not r[5] and r[8] > 3]
    # Match C++ accumulation order, including on Python with compensated sum().
    loss = big_loss = 0.
    for row in eligible:
        if not row[5]:
            loss += row[8]
            if row[8] > 3:
                big_loss += row[8]
    return dict(decisions=len(rows), same=sum(r[5] for r in rows), eligible=len(eligible),
                loss=loss, big_loss=big_loss,
                candidate_judge=sum(r[18] for r in rows), candidate_played=sum(r[19] for r in rows),
                big=len(big), fixed=sum(r[18] for r in big), unchanged=sum(r[19] for r in big),
                big_features=[sum(r[i] for r in big) for i in (1, 2, 3, 4, 11, 12, 15, 16, 17)])


def coop(lines):
    games = [json.loads(line) for line in lines]
    if len(games) != 10:
        raise ValueError("missing archived games")
    out = [g["out"] for g in games]
    first = [(min(t for t in x if t >= 0), i) for i, x in enumerate(out) if max(x) >= 0]
    single = [(t, i, out[i].index(t)) for t, i in first if out[i].count(t) == 1]
    results = [g["result"] for g in games]
    wdlt = []
    for _, i, seat in single:
        result = results[i]
        if result in (1, 2):
            wdlt.append("L" if result - 1 == seat % 2 else "W")
        else:
            wdlt.append("D" if result == 3 else "T")
    return dict(games=len(games), plies=sum(g["plies"] for g in games),
                results=[results.count(i) for i in range(1, 5)],
                cap=list(map(sum, zip(*(g["cap"] for g in games)))),
                strong=list(map(sum, zip(*(g["strong"] for g in games)))),
                exits=[sum(t >= 0 for t in col) for col in zip(*out)],
                exit_ply_sum=[sum(max(t, 0) for t in col) for col in zip(*out)],
                reasons=[0, *(sum(g["reason"].count(i) for g in games) for i in range(1, 4))],
                first_seat=[sum(s == j for _, _, s in single) for j in range(4)],
                first_wdlt=[wdlt.count(i) for i in "WDLT"],
                first_ply_sum=sum(t for t, _, _ in single),
                simultaneous=len(first) - len(single), no_exit=len(games) - len(first))


def ladder(lines):
    games = [json.loads(line) for line in lines]
    if len(games) != 2:
        raise ValueError("incomplete archive pair")
    return dict(games=len(games), plies=sum(g["plies"] for g in games),
                truncated=sum(g["result"] == 4 for g in games),
                w_d_l=[sum(g["units"] == i and g["result"] != 4 for g in games) for i in (2, 1, 0)],
                nodes=[sum(g[k][2] for g in games) for k in ("hv2", "hv1")])


def cases(dark, workers, extended):
    prefix = ["--dark", dark, "--begin", 200, "--workers", workers]
    fixed = ["h1", dark, 200, 210]
    if not extended:
        yield "coop", coop, "coop_audit", fixed, {}, "coop_audit", [*prefix, "--end", 210]
        yield "mine", mine, "blunder_mine", [*fixed, 2, workers], {"CAND_WIDTH": "3"}, "blunder_mine", [
            *prefix, "--end", 210, "--stride", 2, "--candidate-width", 3]
        modes = {"moved": 6, "wrong": 8}
    else:
        yield "ext", mine, "blunder_mine", ["h1", dark, 200, 201, 5, workers], {
            "CAND_EXT": "2"}, "blunder_mine", [*prefix, "--end", 201, "--stride", 5, "--candidate-ext", 2]
        modes = {"none": 0, "all": 0, "enemy": 1, "partner": 2, "flag": 3, "mine-bomb": 4,
                 "top": 5, "moved-top": 7, "probe": 11, "soft": 6}
    for mode, mask in modes.items():
        stage = "play" if mode == "none" else "oracle"
        wrong, alpha = (.2 if mode == "wrong" else 0), (.5 if mode == "soft" else 1)
        yield mode, ladder, "arena", [stage, 1, dark, f"v1-{dark}-gbdt", 0, 200, 1, workers], {
            "VOI_MASK": str(mask), "VOI_WRONG": str(wrong), "VOI_ALPHA": str(alpha)}, "headroom", [
            *prefix, "--end", 201, "--mode", "moved" if mode == "soft" else mode, "--wrong", wrong, "--alpha", alpha]


def compare(expected, lines):
    if len(lines) != 1:
        raise ValueError("expected one aggregate")
    actual = json.loads(lines[0])
    if not actual.get("diagnosis"):
        raise ValueError("diagnosis marker missing")
    for key, value in expected.items():
        if value != actual[key]:
            raise ValueError(f"aggregate mismatch: {key}")
    return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--reference", required=True, help="archived build tag")
    parser.add_argument("--build", help="omit to produce the archived summaries first")
    parser.add_argument("--workers", type=int, required=True, choices=range(1, 33))
    parser.add_argument("--extended", action="store_true", help="other reveal modes, half dose and extension")
    parser.add_argument("--case", help="one case from the selected suite")
    parser.add_argument("--dark", type=int, choices=(0, 1))
    args = parser.parse_args()
    assets = args.assets.resolve()
    work = assets / "data/derived/diag"
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", tag) for tag in [args.reference, args.build or "unused"]):
        parser.error("invalid build tag")
    if args.case and args.case not in {c[0] for c in cases(0, args.workers, args.extended)}:
        parser.error("unknown case for this suite")
    for dark in ([args.dark] if args.dark is not None else [0, 1]):
        for name, reduce, old, before, env, new, after in cases(dark, args.workers, args.extended):
            if args.case and args.case != name:
                continue
            control = work / args.reference
            path = control / f"{name}-{dark}.json"
            if args.build:
                expected = json.loads(path.read_text(encoding="utf-8"))
                result = compare(expected, invoke(work / args.build, assets, new, after))
            else:
                if path.exists():
                    raise ValueError("archived summary already exists")
                result = reduce(invoke(control, assets, old, before, **env))
                with path.open("x", encoding="utf-8") as stream:
                    json.dump(result, stream)
            print(json.dumps(dict(case=name, mode=dark, compared=bool(args.build), aggregates=result)), flush=True)


if __name__ == "__main__":
    main()

"""Run the locked four-arm single-seat factorial using the C2 arena transport."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from c2_paired_evidence import PLAYER, PROFILES, ROOT, SEEDS, V3, build, digest, labels, paired_interval, play, save

WORK = ROOT / "build/c4a-prior-and-cost/pairs"
ARMS = ("A00", "A10", "A01", "A11")
CONTRASTS = {
    "F1": (-0.5, 0.5, -0.5, 0.5),
    "F2": (-0.5, -0.5, 0.5, 0.5),
    "interaction": (1, -1, -1, 1),
    "cost_only": (-1, 0, 1, 0),
}


def bounds(rows):
    return [mean(labels(row)[i] for row in rows) for i in (1, 2)]


def contrast(limits, coefficients):
    low = sum(c * (lo if c > 0 else hi) for c, (lo, hi) in zip(coefficients, limits, strict=True))
    high = sum(c * (hi if c > 0 else lo) for c, (lo, hi) in zip(coefficients, limits, strict=True))
    return low, high


def compare(panels):
    if not panels:
        return None
    result = {}
    for arm in ARMS:
        rows = [row for panel in panels for row in panel if row["policy"] == arm]
        result[arm] = dict(counts=dict(Counter(labels(row)[0] for row in rows)), bounds=bounds(rows),
                           mean_plies=mean(row["plies"] for row in rows),
                           beyond_140=sum(row["plies"]>140 for row in rows))
    limits = [[bounds([row for row in panel if row["policy"] == arm]) for arm in ARMS] for panel in panels]
    effects = {}
    for term, coefficients in CONTRASTS.items():
        lo, hi = zip(*(contrast(block, coefficients) for block in limits), strict=True)
        effects[term] = dict(bounds=[mean(lo), mean(hi)], interval=[paired_interval(lo)[0], paired_interval(hi)[1]],
                             block_bounds=list(zip(lo, hi, strict=True)))
    return dict(arms=result, effects=effects, blocks=len(panels), games_per_arm=len(panels)*4)


def read_panel(profile, seed, executable, prior, run_missing):
    rules = ROOT / "config" / PROFILES[profile]
    panel, faults = [], 0
    for focal in range(4):
        offset = (seed+focal)%4
        for arm in ARMS[offset:]+ARMS[:offset]:
            row_path = WORK / f"{profile}-{seed}-{focal}-{arm}.json"
            fault = row_path.with_suffix(".fault.json")
            if run_missing and not row_path.exists() and not fault.exists():
                try:
                    save(row_path,play(executable,rules,seed,focal,arm,WORK,prior if arm[1]=="1" else None))
                except Exception as error:
                    save(fault,dict(error=type(error).__name__,seed=seed,focal=focal,arm=arm))
                    raise RuntimeError("factorial transport fault") from None
            if row_path.exists():
                row = json.loads(row_path.read_bytes())
                assert (row["seed"],row["focal"],row["policy"]) == (seed,focal,arm)
                panel.append(row)
            faults += fault.exists()
    if len(panel)==16:
        assert len({(row["opening"],row["first"]) for row in panel})==1
    return panel,faults


def profile_results(profile, executable, prior, run_missing):
    completed, partial, faults = [], 0, 0
    for seed in SEEDS:
        panel, missing = read_panel(profile,seed,executable,prior,run_missing)
        faults += missing
        if len(panel)==16:
            completed.append(panel)
            if run_missing:
                print(f"{profile} block {len(completed)}/{len(SEEDS)}",flush=True)
        else:
            partial += len(panel)
    assert len({block[0]["opening"] for block in completed})==len(completed)
    return dict(planned=len(SEEDS),completed=len(completed),partial_games=partial,technical=faults,
                result=compare(completed))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--prior",required=True,type=Path)
    parser.add_argument("--reveal",action="store_true")
    parser.add_argument("--summarize",action="store_true")
    args=parser.parse_args()
    prior=args.prior.resolve()
    WORK.mkdir(parents=True,exist_ok=True)
    manifest=WORK/"plan.json"
    logical=dict(seeds=list(SEEDS),arms=list(ARMS),cap=400,model=V3,prior_fingerprint=digest(prior),
                 rules={p:digest(ROOT/"config"/f) for p,f in PROFILES.items()})
    assert digest(PLAYER)==V3
    executable=WORK/"c2_evidence_match.exe"
    if not manifest.exists() and not args.summarize:
        executable=build(WORK)
        save(manifest,dict(logical,binary=digest(executable)))
    assert json.loads(manifest.read_bytes())==dict(logical,binary=digest(executable))
    profiles=("dark","reveal") if args.reveal else ("dark",)
    start=perf_counter()
    result={p:profile_results(p,executable,prior,not args.summarize) for p in profiles}
    save(WORK/"summary.json",dict(result,seconds=perf_counter()-start))
    if any(p["technical"] for p in result.values()):
        raise SystemExit("factorial transport failures")


if __name__=="__main__":
    main()

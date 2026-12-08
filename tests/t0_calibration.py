"""Calibrate only the locked iteration panel against the frozen v3 anchor."""

from argparse import ArgumentParser
from collections import Counter
import json
from statistics import mean, variance
from time import perf_counter

from c2_paired_evidence import build, labels, paired_interval, play, save
from p0_3c_certified_paired import ARMS, PLAYER, PRIOR, PRIOR_HASH, PROFILES, ROOT, V3, digest
import state
from t0_power import WORK, block_differences, half_width, historic_panels, plan, score_blocks

PAIRS = (("B","A"),("C","A"))


def contract():
    if not all(x["match"] for x in state.panel_seed_checks().values()):
        raise ValueError("seed manifests failed the frozen hash gate")
    seeds=json.loads((ROOT/state.PANEL_SEEDS["iteration_panel_seeds_sha256"][0]).read_bytes())
    promotion=json.loads((ROOT/state.PANEL_SEEDS["promotion_panel_seeds_sha256"][0]).read_bytes())
    if len(seeds)!=len(set(seeds)) or set(seeds)&set(promotion):
        raise ValueError("iteration seed manifest is not disjoint")
    profiles={p:digest(ROOT/"config"/name) for p,name in PROFILES.items()}
    p0=json.loads((ROOT/"build/p0-3c-certified-paired/plan.json").read_bytes())
    if digest(PLAYER)!=V3 or digest(PRIOR)!=PRIOR_HASH or profiles!=p0["rules"]:
        raise ValueError("P0-3c anchor, prior or rules differ")
    return dict(seeds=seeds,rules=profiles,player=V3,prior=PRIOR_HASH,arms=ARMS,cap=400)


def freeze(settings):
    file=WORK/"calibration-plan.json"
    exe=WORK/"c2_evidence_match.exe"
    if file.exists():
        if json.loads(file.read_bytes())!=dict(settings,binary=digest(exe)):
            raise ValueError("calibration is already locked to different inputs")
    else:
        exe=build(WORK)
        save(file,dict(settings,binary=digest(exe)))
    return exe


def play_block(exe,profile,seed,known_openings):
    arms=list(ARMS)
    rules=ROOT/"config"/PROFILES[profile]
    rows=[]
    for focal in range(4):
        offset=(seed+focal)%len(arms)
        for arm in arms[offset:]+arms[:offset]:
            path=WORK/f"{profile}-{seed}-{focal}-{arm}.json"
            if path.exists():
                row=json.loads(path.read_bytes())
            else:
                row=play(exe,rules,seed,focal,ARMS[arm],WORK,PRIOR if arm in "BC" else None)
                row.update(profile=profile,arm=arm)
            if (row["profile"],row["seed"],row["focal"],row["arm"],row["policy"])!=(profile,seed,focal,arm,ARMS[arm]):
                raise ValueError("frozen calibration leg key differs")
            if not 1<=row["plies"]<=400 or sum(row["decisions"])!=row["plies"]:
                raise ValueError("invalid calibration move count")
            if row["opening"] in known_openings or (rows and (row["opening"],row["first"])!=(rows[0]["opening"],rows[0]["first"])):
                raise ValueError("calibration opening reused or changed within paired block")
            if not path.exists():
                save(path,row)
            rows.append(row)
    return rows


def contrast(blocks,left,right,profile,history):
    endpoints=block_differences(blocks,left,right)
    lows,highs=zip(*endpoints,strict=True)
    n=len(lows)
    if n<2:
        return dict(bounds=[mean(lows),mean(highs)],interval=None)
    lim=[paired_interval(lows)[0],paired_interval(highs)[1]]
    total=(lim[1]-lim[0])/2
    cutoff=(mean(highs)-mean(lows))/2
    pilot_cutoff=max((pilot[profile][left+"-"+right]["high"]-pilot[profile][left+"-"+right]["low"])/2
                     for pilot in history["source"].values())
    raw_prediction=half_width(n,history["profiles"][profile]**.5)
    return dict(bounds=[mean(lows),mean(highs)],interval=lim,variance=[variance(lows),variance(highs)],
                half_width=total,cutoff_half_width=cutoff,prediction_sampling=raw_prediction,
                prediction_cutoff=pilot_cutoff,relative_deviation=total/(raw_prediction+pilot_cutoff)-1,
                block_bounds=endpoints)


def summarize(rows,history,expected):
    profiles=score_blocks(rows)
    result={}
    for profile,blocks in profiles.items():
        group={a:[r for r in rows if r["profile"]==profile and r["arm"]==a] for a in ARMS}
        result[profile]=dict(planned_blocks=expected,blocks=len(blocks))
        if blocks:
            result[profile].update(counts={a:dict(Counter(labels(r)[0] for r in games)) for a,games in group.items()},
                effects={left+"-"+right:contrast(blocks,left,right,profile,history) for left,right in PAIRS})
    return result


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--minutes",type=float,default=120.)
    args=parser.parse_args()
    WORK.mkdir(parents=True,exist_ok=True)
    history=plan()
    settings=contract()
    seeds=settings["seeds"]
    if len(seeds)!=history["iteration_blocks"]:
        raise ValueError("iteration manifest does not match the sizing calculation")
    exe=freeze(settings)
    known={r["opening"] for rows in historic_panels().values() for r in rows}
    layout_by_seed={}
    captured=[]
    start=perf_counter()
    try:
        for profile in PROFILES:
            for i,seed in enumerate(seeds,1):
                if perf_counter()-start>=args.minutes*60:
                    return
                batch=play_block(exe,profile,seed,known)
                opening=(batch[0]["opening"],batch[0]["first"])
                if seed not in layout_by_seed and any(opening[0]==old[0] for old in layout_by_seed.values()):
                    raise ValueError("two calibration seeds produced the same opening")
                if layout_by_seed.setdefault(seed,opening)!=opening:
                    raise ValueError("profiles differ in their layout or first seat")
                captured.extend(batch)
                print(f"Calibration {profile} {i}/{len(seeds)} blocks",flush=True)
    finally:
        result=summarize(captured,history,len(seeds))
        save(WORK/"result.json",dict(seconds=perf_counter()-start,profiles=result,observed_games=len(captured),
                                     leg_seconds=sum(r["seconds"] for r in captured),
                                     plies=sum(r["plies"] for r in captured)))
        data="".join(json.dumps({k:v for k,v in r.items() if k!="seconds"},sort_keys=True,separators=(",",":"))+"\n"
                     for r in captured)
        (WORK/"calibration.jsonl").write_bytes(data.encode("utf-8"))


if __name__=="__main__":
    main()

"""End-of-cycle calibration, sampled loss diagnostics and concise local receipt."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import random
import statistics
import subprocess
import time
from cycle_data import P, CANDIDATES, INDEX, QUICK, RESULTS, all_games, batch_size, statistics_for
from diagnostics import diagnose
from library import moves_text
from measure import bins, elo
from records import C, OUT, append, rows, references, invoke, digest

FIT = OUT / "calibration.jsonl"
JUDGED = OUT / "losses.jsonl"


def fit():
    deals = sorted({g["deal"] for _, g in all_games()})
    hold = set(random.Random(C["bootstrap_seed"]).sample(deals, round(len(deals)*P["hold_percent"]/100)))
    lines, n = [], 0
    for _, g in all_games():
        n += g["plies"]
        moves = moves_text(t["decision"]["move"] for t in g["turns"])
        lines.append(f"{g['deal']} {g['plies']} {int(g['deal'] in hold)} {moves}\n")
    if not lines:
        return
    data = invoke("calibrate", stdin="".join(lines))
    if sum(r["train"]+r["held"] for r in data) != n or len(data) != 3:
        raise ValueError("partial calibration")
    error = sum(r["brier"]*r["held"] for r in data)/sum(r["held"] for r in data)
    record = dict(event=0, seed=C["bootstrap_seed"], games=len(lines), plies=n, phases=data, deals=len(deals),
                  hold_deals=len(hold), brier=error, index=digest(INDEX))
    append(FIT, [record])
    print("calibration", record, flush=True)


def loss_sample():
    pool = []
    for b, g in all_games():
        if b["name"] in CANDIDATES and g["a_score"]==1:
            pool.append(g)
        elif b["name"]=="anchor" and g["a_score"]==0:
            pool.append(g)
    return random.Random(P["judge_seed"]).sample(pool, min(len(pool), P["judge_games"]))


def judge_sample():
    sample = loss_sample()
    if len(sample) != P["judge_games"]:
        return
    with ThreadPoolExecutor(len(sample)) as pool:
        try:
            results = list(pool.map(diagnose, sample))
        except subprocess.TimeoutExpired:
            return
    append(JUDGED, [dict(g, seed=g["deal"], event=i) for i,g in enumerate(results)])
    print("champion losses", len(results), "judged roots", sum(g["judged"] for g in results), flush=True)


def historical():
    data = list(references("v4").values())
    scores = bins(data)
    counts = Counter(g["a_score"] for g in data)
    return dict(wdl=[counts[1], counts[.5], counts[0]], score=statistics.fmean(scores)/4, elo=elo(scores),
                pairs=len(scores), endings=dict(Counter(g["end"] for g in data)))


def next_size(results):
    screened = [r for r in rows(INDEX) if r["name"] in CANDIDATES and r["stage"]=="S"]
    pairs = sum(r["completed"] for r in screened)/2
    actual = [r["pairs"] for r in results.values() if r["status"]!="not_run"]
    if not pairs or not actual:
        return dict(k=None)
    seconds, expected = sum(r["seconds"] for r in screened)/pairs, statistics.fmean(actual)
    return dict(k=batch_size(seconds, expected), pair_seconds=seconds, mean_pairs=expected)


def outcome():
    aa, known, anchor, upper = [statistics_for(k) for k in ("aa","known","anchor","double")]
    a_ok = aa["status"]=="fixed" and aa["decision"]!=1 and aa["identical"] and aa["score"]==.5
    k_ok = known["status"]=="fixed" and known["score"]>.5
    singles = {name: statistics_for(name) for name in CANDIDATES}
    pending = [name for name,r in singles.items() if r["status"]=="undecided"]
    confirm = {name: statistics_for(name,"C") for name,r in singles.items() if r["status"]=="H1"}
    calibration = list(rows(FIT))
    return dict(aa=aa, known=known, aa_pass=a_ok, known_positive=k_ok, known_h1=known.get("decision")==1,
                anchor=anchor, historical=historical(), singles=singles, confirm=confirm,
                calibration=calibration[0]["brier"] if calibration else None, double=upper,
                pending=pending, diagnostics=sum(1 for _ in rows(JUDGED)), forecast=next_size(singles))


def report(start):
    result = outcome()
    for name in result["pending"]:
        append(OUT / "pending.jsonl", [dict(name=name, seed=P["candidate_seed"]+CANDIDATES.index(name)*P["seed_stride"],
                                          event=CANDIDATES.index(name), **result["singles"][name])])
    for name, summary in result["confirm"].items():
        scores = [b["scores"] for b in rows(INDEX) if b["name"]==name and b["stage"]=="C"]
        first = P["candidate_seed"]+CANDIDATES.index(name)*P["seed_stride"]+C["S"]["cap"]
        append(OUT / "confirmation.jsonl", [dict(name=name, event=CANDIDATES.index(name), seed=first,
               next_seed=first+summary["pairs"], scores=scores[-1] if scores else [], **summary)])
    elapsed = time.monotonic()-start
    append(RESULTS, [dict(result, event=0, seed=P["candidate_seed"], elapsed=elapsed,
                          index=digest(INDEX) if INDEX.exists() else None, quick=digest(QUICK) if QUICK.exists() else None)])
    print("sentinels", result["aa_pass"], result["known_positive"], result["known_h1"], flush=True)
    for name, r in result["singles"].items():
        print(name, r["status"], r["pairs"], r["minutes"], r["elo"], flush=True)
    print("next", result["forecast"], "elapsed", elapsed, flush=True)

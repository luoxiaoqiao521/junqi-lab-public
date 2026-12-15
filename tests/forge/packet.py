"""Official verdict, compact cycle diagnostics and the only eligible confirmation state."""
from collections import Counter, defaultdict
import random
import statistics
import subprocess
import time
from cycle_data import CANDIDATES, P, INDEX, RESULTS, QUICK, EPOCH, data_path
from cycle_report import JUDGED
from library import moves_text
from measure import elo
from records import C, OUT, append, rows, invoke, digest

CYCLES = OUT / "cycles.jsonl"
PANEL = OUT / "loss-probes.jsonl"
DETAILS = OUT / "analysis.jsonl"
LADDER = OUT / "ladder.jsonl"


def classify(controls, aa, known, screens, confirmations):
    if not (controls and aa and known) or any(status=="not_run" for status in screens):
        return "invalid"
    return "productive" if "H1" in screens+confirmations else "empty"


def verdict(summary):
    return classify(QUICK.exists(), summary["aa_pass"], summary["known_positive"] and summary["known_h1"],
                    [r["status"] for r in summary["singles"].values()], [r["status"] for r in summary["confirm"].values()])


def champion_findings():
    for g in rows(JUDGED):
        team = g["a_team"] if g["A"]=="v5rt" else 1-g["a_team"]
        for t in g["turns"]:
            f = t["decision"]["judge"]
            if f["team"] == team and f["strict"]:
                yield g,t,f


def measure_losses(deadline):
    # Reuse only this cycle's five judged V2 losses. Do not replay a V1 library with V2 rules.
    roots = {}
    for g,t,f in champion_findings():
        prefix = moves_text(x["decision"]["move"] for x in g["turns"][:t["ply"]])
        roots[f["position"]] = (f"{g['deal']} {t['ply']} {prefix}\n", f["best"], f["played"])
    if not roots or PANEL.exists() or deadline-time.monotonic()<5:
        return
    text = "".join(r[0] for r in roots.values())
    quick, = rows(QUICK)
    hit, depth = {}, {}
    try:
        for name in ["v5rt", *CANDIDATES]:
            if deadline-time.monotonic()<4:
                return
            data = invoke("bench", name, C["nodes"], 0, stdin=text)
            depth[name] = statistics.fmean(r["depth"] for r in data)
            if name=="v5rt" and any(r["move"] != p[2] for r,p in zip(data,roots.values(),strict=True)):
                raise ValueError("V5 resampling diverged")
            if name=="G2":
                data = invoke("bench", name, quick["nodes"], 0, stdin=text)
            hit[name] = sum(r["move"]==p[1] for r,p in zip(data,roots.values(),strict=True))
    except subprocess.TimeoutExpired:
        return
    append(PANEL, [dict(event=0, seed=P["judge_seed"], roots=len(roots), hits=hit, depth=depth,
                        pass_delta={name:(hit[name]-hit["v5rt"])/len(roots) for name in CANDIDATES},
                        source=digest(JUDGED))])


def interval(scores):
    if not scores:
        return None
    rng = random.Random(C["bootstrap_seed"])
    samples = sorted(sum(rng.choices(scores,k=len(scores))) for _ in range(C["bootstrap_repeats"]))
    def rating(net):
        return elo([net/len(scores)])
    return [rating(samples[len(samples)//40]), rating(samples[-1-len(samples)//40])]


def games_in_prefix(name, n):
    first = P["candidate_seed"]+CANDIDATES.index(name)*P["seed_stride"]
    for b in rows(INDEX):
        if b["name"] == name and b["stage"]=="S":
            for pair in rows(data_path(b["event"])):
                if pair["seed"] < first+n:
                    yield from pair["games"]


def details(summary):
    quick = next(rows(QUICK), {})
    endings, proof, clock = Counter(), Counter(), Counter()
    groups = defaultdict(list)
    teams = {t["decision"]["seat"]: t["decision"]["judge"]["team"] for g in rows(JUDGED) for t in g["turns"]}
    for b in rows(INDEX):
        if b["name"] in CANDIDATES and b["stage"]=="S":
            groups[b["name"]].append(b)
    traces = {}
    for name, item in summary["singles"].items():
        series = groups[name]
        scores = series[-1]["scores"] if series else []
        moves, nodes, depths = 0, 0, 0
        traces[name] = dict(points=[[b["pairs"], b["llr"]] for b in series], reason=item["status"],
                            elo=item["elo"], interval=interval(scores), triggers=item.get("triggers",0))
        for g in games_in_prefix(name, item["pairs"]):
            for turn in g["turns"]:
                d = turn["decision"]
                if teams.get(d["seat"]) == g["a_team"]:
                    moves += 1
                    nodes += d["nodes"]
                    depths += d["depth"]
            if g["a_score"] >= .5:
                phase = sum(g["plies"]>=p for p in P["phase_ends"])
                last = g["turns"][-1]["hindsight"]["tag"]
                reason = "flag" if last in ("bomb_flag","flag_taken") else "exhausted"
                if g["end"] != 1:
                    reason = "quiet71" if g["end"]==2 else "other"
                kind = "loss" if g["a_score"]==1 else "draw"
                endings[f"{kind}-{reason}-{phase}"] += 1
            if name=="G3":
                for turn in g["turns"]:
                    d = turn["decision"]
                    if d["proof_nodes"]:
                        proof.update(calls=1, wins=d["triggers"], proof_nodes=d["proof_nodes"], nodes=d["nodes"])
            if name=="G8":
                ticks = sum(t["decision"]["triggers"]>0 for t in g["turns"])
                clock.update(games=int(ticks>0), moves=ticks)
        traces[name].update(moves=moves, nodes=nodes, mean_depth=depths/moves if moves else None,
                            trigger_per_move=item.get("triggers",0)/moves if moves else None)
    tags = Counter(t["hindsight"]["tag"] for _,t,_ in champion_findings())
    speed = quick["nps"][1]/quick["nps"][0] if quick else None
    return dict(event=0, seed=C["bootstrap_seed"], traces=traces, g3=proof, proof_time_fraction=None,
                g4_marginal_nodes=None, g8=clock, g2_nps_ratio=speed, endings=endings,
                loss_labels=tags, probes=next(rows(PANEL),None), aa_llr=summary["aa"]["llr"],
                known_elo=summary["known"]["elo"], known_pairs=summary["known"]["pairs"])


def promotions(summary, status):
    entries = [dict(event=0, seed=P["anchor_seed"], parent=None, champion="v5rt", elo_chain=[],
                    anchor=summary["anchor"].get("elo"), rules=C["rules"])]
    if status=="productive":
        for name, r in summary["confirm"].items():
            if r["status"]=="H1":
                seed = P["candidate_seed"]+CANDIDATES.index(name)*P["seed_stride"]+C["S"]["cap"]
                entries.append(dict(event=len(entries), seed=seed, parent="v5rt", champion=name,
                                    elo_chain=[r["elo"]], nodes=r["nodes"], mode="time" if name=="G2" else "nodes"))
    return entries


def finalize():
    summary, = rows(RESULTS)
    status = verdict(summary)
    if CYCLES.exists():
        saved, = rows(CYCLES)
        if saved["source"] != digest(RESULTS) or saved["cycle_verdict"] != status:
            raise ValueError("cycle receipt mismatch")
        return
    if status!="productive" and not DETAILS.exists():
        append(DETAILS, [details(summary)])
    if not LADDER.exists():
        append(LADDER, promotions(summary,status))
    # The batch report may include provisional C prefixes. Only this record can transfer them.
    carry = []
    if status!="invalid":
        carry = [r for r in rows(OUT/"confirmation.jsonl") if not r.get("decision") and r["pairs"]<C["C"]["cap"]]
    epoch, = rows(EPOCH)
    receipt = dict(event=0, seed=summary["seed"], cycle_verdict=status, source=digest(RESULTS), carry=carry,
                   analysis=digest(DETAILS) if DETAILS.exists() else None, elapsed=time.monotonic()-epoch["start"],
                   forecast=summary["forecast"], ladder=digest(LADDER))
    append(CYCLES, [receipt])
    print("cycle_verdict", status, "elapsed", round(receipt["elapsed"],2), flush=True)


if __name__ == "__main__":
    finalize()

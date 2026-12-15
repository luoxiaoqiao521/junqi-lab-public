"""Replay the accepted prefixes from local games and check the time-bounded receipts."""
from collections import defaultdict
import json
from cycle import WINDOW
from cycle_data import CANDIDATES, P, INDEX, QUICK, RESULTS, batch_size, data_path, matchup, all_games
from cycle_report import FIT, JUDGED, loss_sample, outcome
from ladder import clock_nodes
from measure import bins, elo, sequential
from records import C, OUT, digest, invoke, metadata, rows
from packet import CYCLES, DETAILS, LADDER, classify, verdict, promotions


def fingerprints(item):
    return all(item[k] == v for k,v in metadata().items() if k != "revision")


def speed():
    bench, = rows(QUICK)
    for a, b, c in zip(bench["control"], bench["audit"], bench["timed"], strict=True):
        if any(a[k] != b[k] or a[k] != c[k] for k in ("deal", "ply", "nodes", "depth", "root", "move")):
            return False
    rates = [sum(m["nodes"] for m in data)/sum(m["seconds"] for m in data)
             for data in (bench["control"], bench["timed"])]
    return (fingerprints(bench) and bench["roots"] == len(bench["audit"]) == P["probe_roots"]
            and bench["exact"] == sum(r["comparisons"] for r in bench["audit"]) > 0
            and bench["nps"] == rates and bench["nodes"] == clock_nodes(C["nodes"], rates[1], rates[0]))


def batch_scores(item, prior):
    name, stage = item["name"], item["stage"]
    seed, a, b, na, nb = matchup(name, stage)
    first = seed+len(prior)
    if (item["seed"], item["nodes"]) != (first,[na,nb]) or not fingerprints(item):
        raise ValueError("budget, seed or profile mismatch")
    scores, count = list(prior), 0
    for pair in rows(data_path(item["event"])):
        deal = pair["seed"]
        if not fingerprints(pair) or deal != first+pair["event"] or pair["batch"] != item["event"]:
            raise ValueError("broken local evidence")
        for g in pair["games"]:
            count += 1
            if ((g["deal"],g["A"],g["B"],g["nodes_a"],g["nodes_b"]) != (deal,a,b,na,nb)
                    or g["plies"] != len(g["turns"]) or any(t["decision"]["nodes"]>max(na,nb) for t in g["turns"])):
                raise ValueError("wrong matchup or node budget")
        if len(pair["games"]) == 2 and deal == seed+len(scores):
            scores.extend(bins(pair["games"]))
    if item["completed"] != count:
        raise ValueError("bad completion counter")
    return scores


def prefixes():
    states, stopped = defaultdict(list), {}
    for i, item in enumerate(rows(INDEX)):
        name, stage = item["name"], item["stage"]
        key = name, stage
        if item["event"] != i or key in stopped or stage=="C" and stopped.get((name,"S")) != 1:
            return False
        if name in CANDIDATES and item["requested"] > P["batch"]:
            return False
        scores = batch_scores(item, states[key])
        check = sequential(stage, scores) if scores else dict(decision=0, pairs=0, llr=0., bins=[0]*5)
        if name in ("aa","known","anchor"):
            check["pairs"] = len(scores)
        if any(item[k] != v for k,v in check.items()) or item["surplus"] != len(scores)-check["pairs"]:
            return False
        states[key] = scores[:check["pairs"]]
        if item["decision"]:
            stopped[key] = item["decision"]
        if item["scores"] != states[key] or item["elo"] != (elo(states[key]) if states[key] else None):
            return False
        if name in CANDIDATES and stage=="S" and len(states[key]) > P["cap"]:
            return False
    return True


def calibrated():
    saved, = rows(FIT)
    games, plies, deals = 0, 0, set()
    for _, game in all_games():
        games += 1
        plies += game["plies"]
        deals.add(game["deal"])
    phases = saved["phases"]
    return (fingerprints(saved) and saved["index"] == digest(INDEX)
            and (saved["games"],saved["plies"],saved["deals"]) == (games,plies,len(deals))
            and saved["hold_deals"] == round(len(deals)*P["hold_percent"]/100)
            and sum(p["train"]+p["held"] for p in phases) == plies and len(phases) == 3
            and all(0 <= p["brier"] <= 1 and min(p["held"],p["train"]) > 0 for p in phases)
            and saved["brier"] == sum(p["brier"]*p["held"] for p in phases)/sum(p["held"] for p in phases))


def judgments():
    diagnosed = list(rows(JUDGED))
    if len(diagnosed)!=P["judge_games"]:
        return False
    for g, r in zip(loss_sample(), diagnosed, strict=True):
        if not fingerprints(r) or r["judged"] != g["plies"] or any(r[k]!=g[k] for k in ("deal","a_team","result")):
            return False
        for u,t in zip(r["turns"],g["turns"],strict=True):
            if u["decision"]["judge"]["played"] != t["decision"]["move"]:
                return False
    return True


def reports(saved):
    actual = json.loads(json.dumps(outcome()))
    if any(saved[k] != v for k,v in actual.items()) or saved["index"] != digest(INDEX):
        return False
    if saved["pending"] != [p["name"] for p in rows(OUT/"pending.jsonl")]:
        return False
    continued = {r["name"]: r for r in rows(OUT/"confirmation.jsonl")}
    if set(continued) != set(saved["confirm"]):
        return False
    for name, r in continued.items():
        if len(r["scores"]) != r["pairs"] or r["next_seed"] != r["seed"]+r["pairs"]:
            return False
        if r["scores"] and sequential("C", r["scores"])["llr"] != r["llr"]:
            return False
    return True


def verdict_ok(saved):
    if classify(True, True, True, ["H1","not_run"], ["H1"])!="invalid":
        return False
    if classify(True, True, False, ["H1"], [])!="invalid" or classify(False, True, True, ["H1"], [])!="invalid":
        return False
    if classify(True, True, True, ["H0","undecided"], [])!="empty":
        return False
    if classify(True, True, True, ["H0"], ["H1"])!="productive":
        return False
    receipt, = rows(CYCLES)
    status = verdict(saved)
    if (receipt["cycle_verdict"]!=status or receipt["source"]!=digest(RESULTS) or receipt["elapsed"]>=3600
            or (status=="invalid" and receipt["carry"]) or receipt["ladder"]!=digest(LADDER)):
        return False
    for expected, row in zip(promotions(saved,status), rows(LADDER), strict=True):
        if not fingerprints(row) or any(row[k] != v for k,v in expected.items()):
            return False
    return status=="productive" or (DETAILS.exists() and receipt["analysis"]==digest(DETAILS))


def gates():
    saved, = rows(RESULTS)
    return dict(native=invoke("fixtures")[0]["ok"], time=0<saved["elapsed"]<WINDOW[-1]<=3600,
                schedule=batch_size(P["pair_ms"]/1000,P["expected_pairs_centi"]/100)==len(CANDIDATES)==4,
                speed=speed(), aa=saved["aa_pass"], known=saved["known_positive"] and saved["known_h1"],
                control=saved["anchor"]["status"]=="fixed", prefixes=prefixes(),
                calibration=FIT.exists() and calibrated(), judgments=judgments(), reports=reports(saved),
                verdict=verdict_ok(saved))

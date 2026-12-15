"""Audit the second cycle. Bench timing is excluded from the paired equality assertions."""
from measure import bins, sequential, elo
from records import C, OUT, HOME, invoke, rows, metadata, digest
from round_panel import R, PANEL, PROFILE, B3, CLOSE, BEFORE, match_exact, encode
from round_gates import GATES, BASE, SEARCH, SPEED, curve, compare
from second import SUMMARY, LADDER, LOSSES, FIT, NEXT, entrants, forecast, games
from stream import tags, P, SENTINELS, TRIALS, verify_controls


def same_metadata(row, current=True):
    fields = ["config_hash","rules_hash","observation_hash","layout_hash"]
    if current:
        fields.append("program")
    return all(row[k]==metadata()[k] for k in fields)


def bank():
    panel = list(rows(PANEL))
    if len(panel)!=R["roots"] or len({r["position"] for r in panel})!=R["roots"]:
        return False
    # Rejudge the fixed roots with the final standard binary, independently of the pilot.
    from records import ROOT
    replay = invoke("bank", stdin=encode(panel,True), exe=ROOT/"build/forge.exe")
    source = digest(HOME/"problems.jsonl")
    for i,(r,f) in enumerate(zip(panel,replay,strict=True)):
        if (not same_metadata(r,False) or not r["strict"] or r["event"]!=i or r["source"]!=source
                or min(r["previous"],r["loss"])<C["loss"] or any(r[k]!=v for k,v in f.items())):
            return False
    return True


def measured(probe, panel):
    data = probe["results"]
    if probe["panel"]!=digest(PANEL) or probe["count"]!=len(panel) or len(data)!=len(panel):
        return False
    if any((p["deal"],p["ply"])!=(r["deal"],r["ply"]) for p,r in zip(panel,data)):
        return False
    actual = sum(t["nodes"] for t in data)
    return (actual==probe["nodes"] and actual/sum(t["seconds"] for t in data)==probe["nps"]
            and probe["hits"]==sum(r["move"]==p["best"] for r,p in zip(data,panel)))


def equivalent(row, ref, panel):
    if not row["passed"]:
        return row["mismatch"] is not None
    audit = row["audit"]
    return (measured(row["trial"],panel) and match_exact(ref,row["trial"]) is None
            and match_exact(ref,{"results":audit}) is None and row["ratio"]==row["trial"]["nps"]/ref["nps"]
            and row["checked"]==sum(r["comparisons"] for r in audit)>0)


def pilot():
    scale, = rows(B3)
    profile, = rows(PROFILE)
    close, = rows(CLOSE)
    panel = list(rows(PANEL))
    if not all(same_metadata(item,False) and item["program"]==panel[0]["program"] for item in (profile,scale,close)):
        return False
    if profile["hot"]!=sorted(profile["shares"],key=profile["shares"].get,reverse=True)[:3]:
        return False
    series = scale["series"]
    if (set(profile["hot"])!=set(SPEED[1:]) or [r["budget"] for r in series[:4]]!=R["probe_nodes"]
            or [r["name"] for r in series]!=["v5rt"]*4+["v4","v3"] or not all(measured(r,panel) for r in series)):
        return False
    hits = [r["hits"] for r in series[:4]]
    return (scale["monotone"]==all(a<b for a,b in zip(hits,hits[1:])) and scale["wall"]<=R["b3_seconds"]
            and equivalent(close,series[2],panel) and close["prior"]==digest(BEFORE/"cycles.jsonl"))


def sentinels():
    record, = rows(SENTINELS)
    if not same_metadata(record):
        return False
    for key in ("old","stream"):
        run = record[key]
        if not (0<run["busy"]<=1 and len(run["games"])==60 and run["seconds_per_pair"]==run["wall"]/30):
            return False
    checks = verify_controls(record["old"],record["stream"])
    return checks==record["checks"] and all(r["passed"] for r in checks.values())


def gates_ok():
    ref, = rows(BASE)
    panel = list(rows(PANEL))
    checks = list(rows(GATES))
    if not same_metadata(ref) or not measured(ref,panel) or [r["name"] for r in checks]!=[*SPEED,*SEARCH]:
        return False
    for row in checks:
        name = row["name"]
        path = OUT/f"probe-{name}.jsonl"
        result, = rows(path)
        if row["source"]!=digest(path) or not same_metadata(row) or not same_metadata(result):
            return False
        if name in SPEED:
            if not equivalent(result,ref,panel):
                return False
            if not result["passed"]:
                if row["status"]!="different":
                    return False
                continue
            if row["estimated"]!=curve(row["ratio"]) or row["status"]!="equivalent":
                return False
            result = result["trial"]
        elif (row["status"]=="enter") != (row["changed"]>0 and row["ratio"]>=R["speed_floor_percent"]/100):
            return False
        if not measured(result,panel) or any(row[k]!=v for k,v in compare(result,ref).items()):
            return False
    return True


def series_ok(trial):
    name = trial["name"]
    path = OUT/f"matches-{name}-S.jsonl"
    scores, seen = [], set()
    for i,pair in enumerate(rows(path)):
        if (pair["seed"]!=trial["seed"]+i or pair["event"]!=i or not same_metadata(pair)
                or pair["tags"]!=tags(pair["games"]) or pair["arrival"] in seen):
            return False
        seen.add(pair["arrival"])
        for g in pair["games"]:
            if (g["deal"],g["A"],g["B"],g["nodes_a"],g["nodes_b"])!=(pair["seed"],name,"v51",C["nodes"],C["nodes"]):
                return False
        scores.extend(bins(pair["games"]))
        v = sequential("S",scores)
        if v["pairs"]!=len(scores) or any(pair[k]!=x for k,x in v.items()):
            return False
    return (trial["source"]==digest(path) and trial["elo"]==elo(scores) and len(scores)<=P["cap"]
            and all(trial[k]==x for k,x in v.items()) and (len(scores)==P["cap"] or bool(v["decision"])))


def screening():
    measured_trials = list(rows(TRIALS))
    return [r["name"] for r in measured_trials]==entrants() and all(series_ok(r) for r in measured_trials)


def receipt():
    report, = rows(SUMMARY)
    ladder = list(rows(LADDER))
    close, = rows(CLOSE)
    previous, = rows(BEFORE/"cycles.jsonl")
    trials = list(rows(TRIALS))
    outcome = "productive" if any(r["decision"]==1 for r in trials) else "empty"
    nominated = [r for r in trials if r["stage"]=="S" and r["decision"]==1]
    for r,item in zip(nominated,rows(NEXT),strict=True):
        if (item["name"]!=r["name"] or item["next_seed"]!=r["seed"]+C["S"]["cap"]
                or item["scores"] or item["llr"] or item["source"]!=digest(SUMMARY)):
            return False
    return (same_metadata(report) and report["cycle_verdict"]==outcome and report["elapsed"]<3600
            and report["g2"]["estimated"]==curve(close["ratio"]) and report["g2"]["prior_count"]==90
            and previous["carry"][0]["pairs"]==90 and not (OUT/"matches-G2-C.jsonl").exists()
            and report["trials"]==trials and report["gates"]==list(rows(GATES))
            and report["forecast"]==forecast(trials) and report["ladder"]==digest(LADDER)
            and ladder[-1]["parent"]=="v5rt" and ladder[-1]["champion"]==report["champion"]=="v51"
            and all(r["seconds"]<=1200 for r in rows(OUT/"blocks.jsonl")))


def diagnostics():
    data = list(games(True))
    fit, = rows(FIT)
    if fit["games"]!=len(data) or fit["plies"]!=sum(g["plies"] for g in data) or not 0<=fit["brier"]<=1:
        return False
    eligible = {(g["deal"],g["a_team"]) for g in games() if g["a_score"]==1}
    losses = list(rows(LOSSES))
    return len(losses)==min(P["judge_games"],len(eligible)) and all(
        (r["deal"],r["a_team"]) in eligible and r["judged"]==r["plies"] for r in losses)


def verify():
    return dict(bank=bank(), profile_and_equivalence=pilot(), sentinels=sentinels(), admission=gates_ok(),
                prefix=screening(), diagnostics=diagnostics(), verdict=receipt())

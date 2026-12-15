"""Audit frozen third-cycle measurements without additional self-play or candidate selection."""
from measure import bins, sequential, elo
from records import C, OUT, ROOT, digest, invoke, rows, metadata
from round_gates import GATES, compare
from round_panel import PANEL, PROFILE, R, BEFORE, encode, match_exact
from stream import P, SENTINELS, tags, verify_controls
from third import (N, T, START, OLD, SUMMARY, REFERENCE, PROBE, PACK, UPPER, LOW, TRAIN, FIT, MODEL, one,
                   done, parent, champion, current, reference, timed_nodes, fit, weights, split, upper_prefix)
from third_report import LADDER, LOSSES, FACTS, NEXT, findings, page, ladder, curve, pairs, statistics
from verify_second import equivalent, measured, same_metadata


def sentinels():
    start = one(START)
    controls = one(SENTINELS)
    old = one(OLD/"sentinels.jsonl")
    checks = verify_controls(old["stream"],controls["stream"])
    return (start["source"]==digest(OLD/"confirmation.jsonl") and same_metadata(start) and same_metadata(controls)
            and controls["champion"]=="v51" and checks==controls["checks"] and all(v["passed"] for v in checks.values())
            and len(controls["stream"]["games"])==2*(P["aa_pairs"]+P["known_pairs"]))


def pack():
    panel = list(rows(PANEL))
    if len(panel)!=200 or digest(PANEL)!=one(OLD/"cycles.jsonl")["panel"]:
        return False
    for path,old in [(REFERENCE,"champion.jsonl"),(PROBE,"probe-G6.jsonl")]:
        control = one(path)
        if not same_metadata(control) or not measured(control,panel) or match_exact(control,one(OLD/old)):
            return False
    speed = one(PACK)
    if not same_metadata(speed) or not equivalent(speed,reference(),panel) or speed["parent"]!=parent():
        return False
    if speed["passed"]:
        # Run the standard binary with a leaf and move-generation oracle on all 200 roots.
        tests = invoke("bench",parent()+"pack",N,2,stdin=encode(panel),exe=ROOT/"build/forge.exe")
        if match_exact(reference(),{"results":tests}) or sum(r["comparisons"] for r in tests)!=speed["checked"]:
            return False
    report = one(PROFILE)
    times = {k:sum(r["profile"][k][0] for r in report["results"]) for k in report["shares"]}
    return (speed["promote"]==(speed["passed"] and speed["ratio"]>1) and report["name"]==champion()
            and report["count"]==R["profile_roots"] and sorted(times,key=times.get,reverse=True)[:3]==report["hot"]
            and all(report["shares"][k]==v/report["seconds"] for k,v in times.items()))


def check_series(r,expected):
    player,opponent,first,stage,cap,budget = expected
    name = r["name"]
    if (r["player"],r["champion"],r["seed"],r["stage"],r["cap"],r["nodes"])!=expected:
        return False
    scores = one(UPPER)["scores"] if name=="double" else []
    seen = set()
    for i,p in enumerate(pairs(r)):
        if (p["seed"]!=first+i or p["event"]!=i or not same_metadata(p) or p["stage"]!=stage
                or p["tags"]!=tags(p["games"]) or p["arrival"] in seen):
            return False
        seen.add(p["arrival"])
        if any((g["deal"],g["A"],g["B"],g["nodes_a"],g["nodes_b"])!=(first+i,player,opponent,*budget)
               or g["plies"]!=len(g["turns"]) for g in p["games"]):
            return False
        scores.extend(bins(p["games"]))
        result = sequential(stage,scores)
        if len(scores)!=result["pairs"] or any(p[k]!=v for k,v in result.items()):
            return False
    return (r["source"]==digest(OUT/f"matches-{name}-{stage}.jsonl") and r["elo"]==elo(scores)
            and len(scores)<=cap and (len(scores)==cap or result["decision"]!=0)
            and all(r[k]==v for k,v in result.items()) and same_metadata(r))


def series():
    queue = one(OLD/"confirmation.jsonl")
    if (queue["next_seed"]!=T["confirm_seed"] or queue["next_seed"]!=304001 or queue["scores"]
            or queue["source"]!=digest(OLD/"cycles.jsonl") or queue["champion"]!="v51"):
        return False
    spec = {"G6":("G6","v51",304001,"C",300,[N,N]),
            "G6-time":("G6","v51",T["timed_seed"],"S",P["cap"],[timed_nodes(),N]),
            "double":(champion(),champion(),one(UPPER)["seed"],"S",150,[40000,20000])}
    if one(GATES)["status"]=="enter":
        spec["G9"]=("G9",champion(),T["policy_seed"],"S",P["cap"],[N,N])
    trials = done()
    return list(trials)==list(spec) and all(check_series(trials[k],v) for k,v in spec.items())


def doubling():
    prefix = one(UPPER)
    if (prefix["scores"],prefix["seed"],prefix["source"])!=upper_prefix():
        return False
    if prefix["scores"]:
        games = [g for b in rows(BEFORE/"batches.jsonl") if b["name"]=="double"
                 for p in rows(BEFORE/f"batch-{b['event']:03d}.jsonl") if p["seed"]<prefix["seed"] for g in p["games"]]
        if bins(games)!=prefix["scores"] or parent()!="v51":
            return False
    low = one(LOW)
    if low["champion"]!=champion() or low["count"]!=P["known_pairs"]:
        return False
    if parent()=="v51":
        return low["source"]==digest(SENTINELS) and low["elo"]==one(SENTINELS)["checks"]["known"]["elo"]
    scores = bins(low["games"])
    return (all((g["nodes_a"],g["nodes_b"],g["A"],g["B"])==(N,N//2,champion(),champion()) for g in low["games"])
            and len(scores)==low["count"] and elo(scores)==low["elo"] and low["llr"]==sequential("S",scores)["llr"])


def training():
    model = one(FIT)
    data = list(rows(TRAIN))
    if len(data)!=T["training_deals"] or model["held_deals"]!=sorted(split()) or model["source"]!=digest(TRAIN):
        return False
    for i,g in enumerate(data):
        if (g["deal"]!=T["training_seed"]+i or g["event"]!=i or g["hold"]!=(g["deal"] in split())
                or g["A"]!=champion() or g["B"]!=champion() or g["nodes_a"]!=N or g["nodes_b"]!=N):
            return False
    refit = fit(data)
    # Remove every held position but one deal. No weight may depend on the held set.
    reduced = fit(g for g in data if not g["hold"] or g["deal"]==min(split()))
    return (all(model[k]==v for k,v in refit.items()) and reduced["weights"]==refit["weights"]
            and MODEL.read_text()==weights(refit) and digest(MODEL)==model["model"]
            and model["held"]==sum(g["plies"] for g in data if g["hold"]) and 0<=model["brier"]<=1)


def admission():
    result = one(OUT/"probe-G9.jsonl")
    gate = one(GATES)
    measured_gate = compare(result,current())
    test = invoke("bench","G9",N,0,stdin=encode(rows(PANEL)),exe=ROOT/"build/forge.exe")
    return (same_metadata(result) and measured(result,list(rows(PANEL))) and gate["model"]==digest(MODEL)
            and gate["source"]==digest(OUT/"probe-G9.jsonl") and not match_exact(result,{"results":test})
            and all(gate[k]==v for k,v in measured_gate.items()) and gate["triggers"]==sum(r["triggers"] for r in test)
            and (gate["status"]=="enter")==bool(gate["changed"] and gate["ratio"]>=R["speed_floor_percent"]/100))


def receipt():
    row = one(SUMMARY)
    trials = done()
    success = any(v["decision"]==1 for k,v in trials.items() if k!="double")
    losses = list(rows(LOSSES))
    pending = list(rows(NEXT))
    if (len(pending)!=int(trials.get("G9",{}).get("decision")==1)
            or any(p["source"]!=digest(SUMMARY) or p["pairs"] or p["model"]!=digest(MODEL) for p in pending)):
        return False
    if (row["analysis"]!={k:statistics(r) for k,r in trials.items()} or row["curve"]!=curve()
            or row["problems"]!=findings() or row["gate"]!=one(GATES)):
        return False
    steps = list(rows(LADDER))
    return (row["champion"]==champion()==steps[-1]["champion"] and row["ladder"]==digest(LADDER)
            and len(steps)==len(ladder()) and all(all(s[k]==v for k,v in t.items()) for s,t in zip(steps,ladder()))
            and row["cycle_verdict"]==("productive" if success else "empty") and row["elapsed"]<3600
            and row["trials"]==trials and row["facts"]==digest(FACTS) and FACTS.read_text(encoding="utf8")==page(row)
            and all(term not in page(row) for term in ("layouts","turns","prefix","weights","moves"))
            and len(losses)==P["judge_games"] and all(g["B"]==champion() and g["a_score"]==1 and
                g["judged"]==g["plies"] for g in losses) and all(b["seconds"]<=1200 for b in rows(OUT/"blocks.jsonl")))


def verify():
    return dict(sentinels=sentinels(),pack_profile=pack(),prefix=series(),curve=doubling(),
                policy=training(),admission=admission(),verdict_facts=receipt())

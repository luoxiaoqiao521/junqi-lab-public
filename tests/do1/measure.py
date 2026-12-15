"""Deal-level measurements. Output aggregates only, never a game record."""
from collections import Counter
from math import log, log10
from statistics import mean
from estimate import outcome, scores


def require(ok, message):
    if not ok:
        raise ValueError(message)


def work(rows, budget):
    def timing(label):
        total = sum(r[label]["n"] for r in rows)
        return dict(n=total, avg_ms=sum(r[label]["ms"] for r in rows)/total,
                    max_ms=max(r[label]["max_ms"] for r in rows))

    d1, gate = timing("d1"), timing("gate")
    require(0 < d1["max_ms"] <= 2000 and gate["n"] > 0, "timing guard")
    top = max(r["max_nodes"] for r in rows)
    require(top <= budget and all(0 < r["nodes"] <= r["d1"]["n"]*budget for r in rows), "work guard")
    sums = {k: sum(r[k] for r in rows) for k in
            ("depth2", "nodes", "extensions", "proof_calls", "proof_moves", "vs_zero_changed")}
    return dict(**sums, d1=d1, gate=gate, max_nodes=top, mean_nodes=sums["nodes"]/d1["n"])


def probe(rows, cfg):
    result = work(rows, cfg["nodes"])
    require([r["probe"] for r in rows] == list(range(len(rows))), "missing probe deal")
    require(result["d1"]["n"] == cfg["probe_positions"] == 200 and
            result["depth2"] == 200, "depth-two feasibility")
    require(result["extensions"] > 0 and result["vs_zero_changed"] > 0, "C14")
    return dict(result, deals=len(rows), stride=cfg["probe_stride"])


P1 = 1/(1+10**(-60/400))
BOUND = log(19)


def llr(n, units):
    # Two games per deal, four quarter-point units in the deal mean.
    return (units/4)*log(2*P1)+(n-units/4)*log(2*(1-P1))


def forecast(units, cap):
    # Exact finite-state recursion for draws from the empirical deal histogram.
    # Estimate a fresh screen and separately replay this pilot as a prefix.
    frequency = Counter(units)
    states = {0: 1.0}
    ended = Counter()
    accepted = rejected = 0
    for n in range(1, cap+1):
        following = Counter()
        for total, weight in states.items():
            for score, count in frequency.items():
                mass = weight*count/len(units)
                ratio = llr(n, total+score)
                if ratio >= BOUND:
                    accepted += mass
                elif ratio <= -BOUND:
                    rejected += mass
                else:
                    following[total+score] += mass
                    continue
                ended[n] += mass
        states = following
    left = sum(states.values())
    ended[cap] += left
    require(abs(accepted+rejected+left-1) < 1e-9, "forecast mass")
    running = 0
    for i in sorted(ended):
        running += ended[i]
        if running >= .5:
            median = i
            break
    return dict(expected_deals=sum(n*w for n, w in ended.items()), median_deals=median,
                p_accept=accepted, p_reject=rejected, p_undecided=left)


def replay(units):
    total = 0
    for n, x in enumerate(units, 1):
        total += x
        ratio = llr(n, total)
        if abs(ratio) >= BOUND:
            return dict(n=n, llr=ratio, boundary="accept" if ratio > 0 else "reject")
    return dict(n=len(units), llr=ratio, boundary="pending")


def controls():
    require(replay([4]*20)["n"] == 19 and replay([4]*20)["boundary"] == "accept" and
            replay([0]*20)["n"] == 16 and replay([0]*20)["boundary"] == "reject" and
            replay([2]*20)["boundary"] == "pending" and forecast([4], 200)["expected_deals"] == 19,
            "deal unit or boundary error")


def elo(p):
    return 400*log10(p/(1-p)) if 0 < p < 1 else ("+inf" if p else "-inf")


def distribution(units, cap):
    score = mean(units)/4
    return dict(score=score, elo=elo(score), quarters=[units.count(i) for i in range(5)],
                pilot_path=replay(units), forecast=forecast(units, cap))


def pilot(rows, cfg):
    count = cfg["pilot_deals"]
    require([(r["deal"], r["team"]) for r in rows] == [(i, t) for i in range(count) for t in (0, 1)],
            "incomplete or duplicated pairs")
    require(all(r["actors"] == 15 and r["plies"] == r["d1"]["n"] + r["gate"]["n"] for r in rows),
            "missing seat or decision")
    pairs = list(zip(rows[::2], rows[1::2]))
    require(all(a["first"] == b["first"] for a, b in pairs), "unmatched opening")
    units = [[int(2*sum(scores(r, r["team"])[bound] for r in pair)) for pair in pairs] for bound in (0, 1)]
    labels = [outcome(r, r["team"]) for r in rows]
    stats = work(rows, cfg["nodes"])
    stats.pop("vs_zero_changed")
    hist = lambda values: dict(sorted(Counter(values).items()))
    estimates = dict(lower=distribution(units[0], cfg["screen_cap"]))
    if units[0] != units[1]:
        estimates["upper"] = distribution(units[1], cfg["screen_cap"])
    return dict(stats, **estimates, deals=count, games=len(rows), wdl=[labels.count(k) for k in
                ("win", "draw", "loss", "truncated")], transitions=hist(a+"->"+b for a,b in zip(labels[::2], labels[1::2])),
                first_flag=hist(("d1" if r["first_flag_lost_by"]==0 else "gate" if r["first_flag_lost_by"]==1
                                else "none")+"->"+label for r,label in zip(rows,labels)),
                ends=hist(str(r["end_reason"]) for r in rows), mean_plies=mean(r["plies"] for r in rows),
                max_plies=max(r["plies"] for r in rows), beyond140=sum(r["plies"]>140 for r in rows),
                **{k: [sum(r[k][i] for r in rows) for i in range(2)]
                   for k in ("contacts", "flags_lost", "reveals", "retirements")})


def check_frozen(report, cfg):
    p, match = report["probe"], report["pilot"]
    require(p["d1"]["n"] == p["depth2"] == 200 and 0 < p["vs_zero_changed"] <= 200, "probe receipt")
    require(match["deals"] == 20 and match["games"] == 40 == sum(match["wdl"]) and
            sum(match["transitions"].values()) == 20 and sum(match["ends"].values()) == 40, "game receipt")
    for batch in (p, match):
        require(batch["max_nodes"] <= cfg["nodes"] and batch["d1"]["max_ms"] <= 2000 and
                batch["extensions"] > 0 and batch["gate"]["avg_ms"] > 0, "budget receipt")
    w, d, _, unknown = match["wdl"]
    for bound in range(1+int(unknown>0)):
        dist = match["upper" if bound else "lower"]
        units = [i for i,n in enumerate(dist["quarters"]) for _ in range(n)]
        require(len(units) == 20 and sum(units) == 2*(w+bound*unknown)+d and
                dist["score"] == mean(units)/4 and dist["elo"] == elo(dist["score"]), "deal scoring")
        predicted = forecast(units, cfg["screen_cap"])
        require(all(abs(v-dist["forecast"][k]) < 1e-9 for k,v in predicted.items()), "screen forecast")
        if dist["pilot_path"]["boundary"] == "pending":
            require(dist["pilot_path"]["llr"] == llr(20, sum(units)), "pilot likelihood")

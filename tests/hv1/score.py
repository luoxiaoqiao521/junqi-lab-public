"""Whole-deal scoring and bounded-mean inference. No per-ply board data."""
from collections import Counter
from math import exp, log10
import json
import sys
import numpy as np
from build import HERE, WORK, PLAN, digest


def require(x, msg):
    if not x:
        raise ValueError(msg)


def elo(p):
    if p == 0 or p == 1:
        return "-inf" if p == 0 else "+inf"
    return round(400*log10(p/(1-p)), 2)


def bounded_p(x, null):
    """A test of E[score] <= null. Each factor has expectation <= 1
    under the null and is nonnegative for every deal in [0,1]. Mix a
    predeclared grid, then apply Markov. No exchangeability of wins and
    losses within a paired deal, nor Gaussian tails, are required.
    """
    fractions = np.arange(1, 41)/41
    log_e = np.log1p(fractions[:, None]*(x/null-1)).sum(axis=1)
    high = np.max(log_e)
    return min(1., float(exp(-high)/np.exp(log_e-high).mean()))


def lower_score(x, alpha=.025):
    """Invert the monotone bounded-mean test, with no asymptotic model."""
    left, right = 0., 1.
    for _ in range(48):
        mid = (left+right)*.5
        if bounded_p(x, mid) <= alpha:
            left = mid
        else:
            right = mid
    return left


def sign_flip(values):
    """Exact directional swap randomization under the stronger sharp null."""
    hist = Counter({0: 1})
    for value in values:
        step = abs(int(value)-2)
        new = Counter()
        for v, count in hist.items():
            new[v-step] += count
            new[v+step] += count
        hist = new
    observed = sum(int(x)-2 for x in values)
    return sum(k for d, k in hist.items() if d >= observed) / (1 << len(values))


def read_ledger(label):
    path = WORK/f"{label}.jsonl"
    data = [json.loads(line) for line in path.read_bytes().splitlines()]
    require(data[-1].get("complete") and data[-1]["records"] == len(data)-3, "incomplete run")
    meta, panel, player = data[:3]
    require(meta["schema"] == PLAN["schema"] and meta["seed"] == PLAN["seed"], "unrecognized series")
    require(panel["priors"] == ["12098732333837744957", "378460541336134822"] and
            panel["obs"] == ["9610815564032377144", "4760402718683205977"] and
            panel["rules"] == "16911164571526809060", "profile mismatch")
    require(panel["rows"] == [1011, 177, 427] and panel["families"] == [1006, 174, 412] and
            panel["training"] == [831, 371], "partition mismatch")
    require(meta["args"][0] == "play" and len(meta["args"]) in (11, 12), "unexpected action")
    args = meta["args"]
    require(args[1] in ("0", "1") and player["dark"] == int(args[1]) and player["variant"] == args[2]
            and abs(player["shrink"]-int(args[3])/100.) < 1e-10, "unmatched player profile")
    rows = sorted(data[3:-1], key=lambda x: x["event"])
    first, count = map(int, meta["args"][-2:])
    require(len(rows) % 2 == 0 and 0 < len(rows) <= 2*count, "pair count")
    for index, r in enumerate(rows):
        require(r["event"] == first*2+index == 2*r["pair"]+r["team"] and r["team"] == index % 2,
                "out of order, incomplete pair or duplicate")
        require(r["first"] == rows[index ^ 1]["first"] and r["first"] in range(4), "first seat drift")
        require(r["reason"] > 0 and r["result"] in (1, 2, 3, 4), "unfinished game")
        score = 1 if r["result"] >= 3 else 2*int(r["result"] == 1+r["team"])
        require(score == r["units"] and r["a"]["n"]+r["b"]["n"] == r["plies"], "result mismatch")
        for w in (r["a"], r["b"]):
            require(w["n"] == len(w["us"]) and w["nodes"] <= PLAN["champion_nodes"]*w["n"]
                    and min(w["us"], default=0) >= 0, "time or work mismatch")
            if "depths" in w:
                require(len(w["depths"]) == 8 and sum(w["depths"]) == w["n"], "depth ledger")
        if "post" in r:
            for w, k in zip(r["post"], "ab", strict=True):
                require(w["won"] + w["lost"] + w["mutual"] == w["attacks"] == r[k]["contacts"]
                        and 0 <= w["lost_next"] <= w["hit_next"] <= w["survived"] <= r[k]["n"],
                        "postgame coverage")
    return meta, panel, player, rows, data[-1]["seconds"], digest(path)


def intervened(game):
    return any(game[q].get("unsupported", 0) or game[q].get("unextended", 0) for q in "ab")


def limits(values, alpha=.05):
    return [float(v) for v in np.quantile(values, [alpha/2, 1-alpha/2])]


def check_sealed(meta, player, n, frozen, fingerprint):
    args = meta["args"]
    require(meta.get("freeze") == fingerprint and meta.get("plan") == frozen["plan"] and
            meta.get("launcher") == frozen["scripts"]["run.py"], "unsealed evidence")
    require(len(args) == 11 and args[1] in ("0", "1"), "bad final schedule")
    item = frozen["four_dark" if int(args[1]) else "double_open"]
    expected = [item["profile"], str(item["scale"]), item["weights"], "0", "champ", "0", "2"]
    require(args[2:9] == expected and meta.get("models") == item["models"]
            and player["model"] == item["fnv"], "wrong candidate or opponent")
    first, count = map(int, args[-2:])
    require(n == 2*count == 2*frozen["block"] and first % count == 0 and first >= 0 and
            first+count <= frozen["pairs"], "partial or misplaced formal block")


def side_timings(games):
    """Per-side move times, work and event counts, plus per-deal time and move totals."""
    timings = {}
    raw = []
    for side in "ab":
        work = [r[side] for r in games]
        us = np.array([u for w in work for u in w["us"]])
        ms = np.array([sum(w["us"])*.001+w["prefix_ms"] for w in work]).reshape(-1, 2).sum(axis=1)
        counts = np.array([w["n"] for w in work]).reshape(-1, 2).sum(axis=1)
        raw.extend([ms, counts])
        timings[side] = dict(n=len(us), choose_ms=round(float(us.mean())/1000, 3),
               mean_ms=round(float(ms.sum()/len(us)), 3),
               p50_p95_p99_max_ms=[round(float(t)/1000, 3) for t in np.quantile(us, [.5, .95, .99, 1.])],
               over500=sum(w.get("over500", sum(t > 500000 for t in w["us"])) for w in work),
               nodes_per_move=round(sum(w["nodes"] for w in work)/len(us), 1),
               forecasts_per_move=round(sum(w.get("forecasts", 0) for w in work)/len(us), 1),
               max_forecasts=max(w.get("max_forecasts", 0) for w in work),
               **{k: sum(w[k] for w in work) for k in ["contacts", "lost", "retired", "reveals"]})
    return timings, raw


def exceptions(games, rate, target):
    """Sensitivity: charge every truncation and native intervention as a loss."""
    affected = [r for r in games if r["result"] == 4 or intervened(r)]
    bounds = [rate + sum(v-r["units"]*.5 for r in affected)/len(games) for v in (0, 1)]
    worst = np.array([0 if r["result"] == 4 or intervened(r)
                      else r["units"] for r in games]).reshape(-1, 2).sum(axis=1)/4
    require(abs(worst.mean()-bounds[0]) < 1e-10, "sensitivity mismatch")
    return dict(games=len(affected), low_high_elo=[elo(z) for z in bounds],
        low_score=round(float(worst.mean()), 6), low_p150=bounded_p(worst, target),
        low_elo_lower975=elo(lower_score(worst)),
        fallback_calls=[sum(r[q].get("unsupported", 0) for r in games) for q in "ab"],
        unextended_calls=[sum(r[q].get("unextended", 0) for r in games) for q in "ab"],
        end_reasons=dict(Counter(r["reason"] for r in games)))


def bootstrap(base, timings, x, raw, rng, reps):
    """Deal-level multinomial bootstrap of score and of each side's time per move."""
    n = len(x)
    boot = []
    arr = np.array([x, *raw]).T
    for start in range(0, reps, 2000):
        block = rng.multinomial(n, np.full(n, 1/n), size=min(2000, reps-start))
        boot.append(block @ arr)
    scores, ta, na, tb, nb = np.vstack(boot).T
    base["score95"] = [round(z, 6) for z in limits(scores/n)]
    base["elo95"] = [elo(z) for z in limits(scores/n)]
    base["elo975"] = [elo(z) for z in limits(scores/n, .025)]
    for side, arr_time in zip("ab", [ta/na, tb/nb]):
        timings[side]["mean95"] = [round(z, 3) for z in limits(arr_time)]
    base["timing"] = timings
    base["ratio"] = round(timings["a"]["mean_ms"]/timings["b"]["mean_ms"], 4)
    base["ratio95"] = [round(z, 4) for z in limits(ta/na/(tb/nb))]


def describe(base, timings, games, x):
    """Descriptive subsets; none of them enters the confirmatory test."""
    native = np.array([not intervened(r)
                       for r in games]).reshape(-1, 2).all(axis=1)
    if native.any():
        # A post-game subset is descriptive only. Pessimistic bounds above
        # keep the original denominator and avoid selecting short games.
        base["native_pairs"] = dict(n=int(native.sum()), score=round(float(x[native].mean()), 6),
                                   elo=elo(float(x[native].mean())))
    base["by_team"] = [round(float(np.mean([r["units"]*.5 for r in games if r["team"] == t])), 6)
                       for t in (0, 1)]
    base["by_first"] = [round(float(np.mean([r["units"]*.5 for r in games
                              if (r["first"]%2 == r["team"]) == yes])), 6) for yes in (True, False)]
    if "depths" in games[0]["a"]:
        for q in "ab":
            timings[q]["depths"] = list(map(sum, zip(*(r[q]["depths"] for r in games), strict=True)))
    if "post" in games[0]:
        base["post"] = [{key: round(sum(r["post"][i][key] for r in games), 4)
                         for key in games[0]["post"][i]} for i in range(2)]
    base["ref_first"] = [sum(r["first"]%2 != r["team"] for r in games),
                         sum(r["units"]/2 for r in games if r["first"]%2 != r["team"])]


def summarize(labels, full=False):
    games, fingerprints, wall = [], {}, 0
    require(bool(labels), "empty series")
    if full:
        path = HERE/"final.json"
        frozen = json.loads(path.read_bytes())
        fingerprint = digest(path)
        require(frozen["first"] == 0 and frozen["split"] == 2 and frozen["target_elo"] == 150 and
                frozen["resamples"] == PLAN["bootstrap"] and frozen["per_mode_alpha_ppm"] == 25000 and
                frozen["scripts"]["score.py"] == digest(HERE/"score.py"), "statistical protocol drift")
    identity = None
    for label in labels:
        meta, panel, player, rows, seconds, hash_value = read_ledger(label)
        if full:
            check_sealed(meta, player, len(rows), frozen, fingerprint)
        config = (meta["program"], meta["args"][:-2], player, panel, meta["library"])
        if identity is not None:
            require(config == identity, "different score populations")
        identity = config
        games.extend(rows)
        fingerprints[label] = hash_value
        wall += seconds
    games.sort(key=lambda r: r["event"])
    events = [r["event"] for r in games]
    require(events == list(range(events[0], events[0]+len(events))), "gap or duplicate in series")
    if full:
        require(events == list(range(2*frozen["pairs"])), "incomplete frozen sample")
    quarters = np.array([r["units"] for r in games]).reshape(-1, 2).sum(axis=1)
    x = quarters/4
    rng = np.random.default_rng(PLAN["bootstrap_seed"])
    n = len(x)
    # A multinomial is a bootstrap over *deals*. Keep the same draw for
    # score, summed time, and both denominators.
    reps = PLAN["bootstrap"] if full else 2500
    win = sum(r["units"] == 2 for r in games)
    loss = sum(r["units"] == 0 for r in games)
    trunc = sum(r["result"] == 4 for r in games)
    wdl = [win, len(games)-win-loss-trunc, loss, trunc]
    rate = float(x.mean())
    target = 1/(1+10**(-150/400))
    lower = lower_score(x)
    p = {str(e): bounded_p(x, u) for e, u in [(0, .5), (150, target)]}
    base = dict(pairs=n, games=len(games), w_d_l_t=wdl, bins=np.bincount(quarters, minlength=5).tolist(),
                score=round(rate, 6), elo=elo(rate), p=p, p_flip=sign_flip(quarters),
                score_lower975=round(lower, 6), elo_lower975=elo(lower),
                extremes=[elo(rate+j*trunc/len(games)/2) for j in (-1, 1)],
                plies=sum(r["plies"] for r in games), seconds=round(wall, 2))
    timings, raw = side_timings(games)
    bootstrap(base, timings, x, raw, rng, reps)
    base["first_flag_lost"] = {str(k): [len(rr), sum(r["units"] for r in rr)/2]
        for k in (-1, 0, 1) if (rr := [r for r in games if r["first_loss"] == k])}
    base["exceptions"] = exceptions(games, rate, target)
    describe(base, timings, games, x)
    if full:
        base.update(bootstraps=reps, config=identity, ledgers=fingerprints)
    return base


def contrast(left, right):
    """Exploratory difference vs the same champion on the same paired deals."""
    a, u, _, x, _, _ = read_ledger(left)
    b, v, _, y, _, _ = read_ledger(right)
    require(u == v and all(a[k] == b[k] for k in ("plan", "library", "seed", "program"))
            and a["args"][1] == b["args"][1] and a["args"][6:] == b["args"][6:]
            and a["args"][6:9] == ["champ", "0", "1"], "different development opponents or panels")
    require([(r["event"], r["first"]) for r in x] == [(r["event"], r["first"]) for r in y]
            and len(x) == 2*int(a["args"][-1]), "different deals")
    diff = np.array([g["units"]-h["units"] for g, h in zip(x, y, strict=True)]).reshape(-1, 2).sum(axis=1)/4
    rng = np.random.default_rng(PLAN["bootstrap_seed"])
    reps = rng.choice(diff, size=(5000, len(diff))).mean(axis=1)
    return dict(pairs=len(diff), difference=round(float(diff.mean()), 6),
                interval=[round(z, 6) for z in limits(reps)],
                better_same_worse=[int(z.sum()) for z in (diff > 0, diff == 0, diff < 0)])


if __name__ == "__main__":
    args = sys.argv[1:]
    formal = args[0] == "--full"
    if args[0] == "--compare":
        print(json.dumps(contrast(*args[1:])))
    else:
        print(json.dumps(summarize(args[1:] if formal else args, formal), ensure_ascii=False))

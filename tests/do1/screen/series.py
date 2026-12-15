"""Use the pilot's ordered score units and stop on the first boundary."""
from collections import Counter
from math import isclose
from statistics import mean

from estimate import outcome, scores
from measure import BOUND, elo, llr, require, work


def allowance(n, lo, hi, cap, limit):
    # +/- extreme scores give an absolute bound for every intervening look.
    take = min(cap-n, limit)
    for k in range(1, take+1):
        if llr(n+k,lo+4*k) >= BOUND or llr(n+k,hi) <= -BOUND:
            return k
    return take


def path(rows, cap):
    lo = hi = 0
    verdict = "pending"
    n = len(rows)//2
    require(2*n == len(rows) and n <= cap, "pair count")
    for i in range(n):
        a, b = rows[2*i:2*i+2]
        require(verdict == "pending", "continued past first crossing")
        require(a["deal"] == b["deal"] == i and a["first"] == b["first"] and
                (a["team"], b["team"]) == (0, 1) and a["seed"] == b["seed"], "deal pairing")
        for r in (a, b):
            require(r["actors"] == 15 and r["plies"] == r["d1"]["n"]+r["gate"]["n"], "seat coverage")
            l, h = scores(r, r["team"])
            lo += int(2*l)
            hi += int(2*h)
        if llr(i+1,lo) >= BOUND:
            verdict = "accept"
        elif llr(i+1,hi) <= -BOUND:
            verdict = "reject"
        elif i+1 == cap:
            verdict = "undecided"
    return dict(n=n, lo=lo, hi=hi, llr=[llr(n,lo),llr(n,hi)], verdict=verdict)


def check_stops():
    for p, result, count in [(1, "accept", 19), (0, "reject", 16), (.5, "undecided", 150)]:
        n = total = 0
        while n < 150:
            k = allowance(n,total,total,150,4)
            for _ in range(k):
                require(abs(llr(n,total)) < BOUND, "unsafe look-ahead")
                n += 1
                total += int(4*p)
            if abs(llr(n,total)) >= BOUND:
                break
        actual = "accept" if llr(n,total) >= BOUND else "reject" if llr(n,total) <= -BOUND else "undecided"
        require(actual == result and n == count, "stopping control")
    require(isclose(llr(20,68),2.1209532653769596), "prefix control")


def summary(rows, cap, budget):
    decision = path(rows,cap)
    labels = [outcome(r,r["team"]) for r in rows]
    bounds = [decision[k]/(2*len(rows)) for k in ("lo","hi")]
    transition = Counter(a+"->"+b for a,b in zip(labels[::2],labels[1::2]))
    first = Counter(("first" if r["first"]%2==r["team"] else "second")+"->"+label
                    for r,label in zip(rows,labels))
    flags = Counter(str(r["first_flag_lost_by"])+"->"+label for r,label in zip(rows,labels))
    return dict(**decision, cap=cap, wdl=[labels.count(k) for k in ("win","draw","loss","truncated")],
                score=bounds, elo=[elo(p) for p in bounds], transitions=dict(transition), first=dict(first),
                first_flag=dict(flags), mean_plies=mean(r["plies"] for r in rows), max_plies=max(r["plies"] for r in rows),
                beyond140=sum(r["plies"]>140 for r in rows), stats=work(rows,budget),
                **{k: [sum(r[k][i] for r in rows) for i in range(2)] for k in
                   ("contacts","flags_lost","reveals","retirements")})

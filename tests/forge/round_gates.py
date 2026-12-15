"""Measure semantics-preserving speedups separately from search changes."""
import math
import time
from round_panel import R, PANEL, PROFILE, CLOSE, BEFORE, B3, probe, equivalence, match_exact
from records import C, OUT, rows, append, digest, metadata
from stream import SENTINELS, guard

GATES = OUT/"gates.jsonl"
BASE = OUT/"champion.jsonl"
SEARCH = ("G5","G6")
SPEED = ("G1","step","captures","leaf")


def curve(ratio):
    # Join the two measured log-node doublings at 20k. Above 40k use the last measured slope.
    sentinels, = rows(SENTINELS)
    first, = rows(BEFORE/"results.jsonl")
    slope = first["double"]["elo"] if ratio>=1 else sentinels["checks"]["known"]["elo"]
    return math.log2(ratio)*slope


def compare(trial, ref):
    paired = zip(trial["results"],ref["results"],strict=True)
    changed = sum(a["move"]!=b["move"] for a,b in paired)
    speed = trial["nps"]/ref["nps"]
    return dict(changed=changed,rate=changed/ref["count"],ratio=speed,
                mean_nodes=trial["nodes"]/trial["count"], node_delta=trial["nodes"]-ref["nodes"],
                extra_seconds=trial["seconds"]-ref["seconds"], depth=trial["depth"],hits=trial["hits"],
                triggers=sum(r["triggers"] for r in trial["results"]))


def baseline(panel):
    close, = rows(CLOSE)
    prior, = rows(B3)
    control = next(r for r in prior["series"] if r["name"]=="v5rt" and r["budget"]==C["nodes"])
    base = probe(panel,"v51" if close["passed"] else "v5rt",C["nodes"])
    if match_exact(control,base) is not None:
        raise ValueError("champion implementation diverged across builds")
    append(BASE,[base])
    return next(rows(BASE))


def gate(name, panel, base):
    path = OUT / f"probe-{name}.jsonl"
    if name in SPEED:
        audit = equivalence(panel,name,base)
        append(path,[dict(audit,seed=R["panel_seed"],event=0)])
        if not audit["passed"]:
            return dict(status="different",reason=audit["mismatch"])
        summary = compare(audit["trial"],base)
        return dict(summary,status="equivalent",checked=audit["checked"],estimated=curve(summary["ratio"]))
    trial = probe(panel,name,C["nodes"])
    append(path,[trial])
    summary = compare(trial,base)
    reason = ("zero_change" if not summary["changed"] else
              "slow" if summary["ratio"] < R["speed_floor_percent"]/100 else None)
    return dict(summary,status="excluded" if reason else "enter",reason=reason)


def run():
    end = guard()
    sentinels, = rows(SENTINELS)
    if not all(r["passed"] for r in sentinels["checks"].values()):
        raise ValueError("invalid sentinels")
    profile, = rows(PROFILE)
    if set(profile["hot"])!=set(SPEED[1:]):
        raise ValueError("hotspots differ from selected optimizations")
    panel = list(rows(PANEL))
    if len(panel)!=R["roots"] or any(r["rules_hash"]!=metadata()["rules_hash"] for r in panel):
        raise ValueError("wrong V2 panel")
    base = next(rows(BASE),None) or baseline(panel)
    if base["program"]!=metadata()["program"]:
        raise ValueError("mixed binary")
    done = {r["name"] for r in rows(GATES)}
    for name in (*SPEED,*SEARCH):
        if name in done:
            continue
        if end-time.monotonic()<100:
            return 3
        started = time.monotonic()
        summary = gate(name,panel,base)
        entry = dict(summary,name=name,seed=R["panel_seed"],event=len(done),seconds=time.monotonic()-started,
                     source=digest(OUT/f"probe-{name}.jsonl"))
        append(GATES,[entry])
        done.add(name)
        print(name,summary,flush=True)
    return 0


if __name__=="__main__":
    raise SystemExit(run())

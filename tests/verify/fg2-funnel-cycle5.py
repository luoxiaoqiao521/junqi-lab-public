"""FG2. Replay frozen controls and audit first-divergence paired measurements."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/forge"))
os.environ["FG_RUN"] = "rv2-hour5"
from funnel import (C, F, N, P, CHAMP, SPEC_HASH, OLD, OUT, CONTROL, PILOT, agreement, checked, digest,
                    elo, invoke, job, metadata, one, rows, score, sequential, summary,
                    validate, verify_controls)


def fixtures():
    validate(F)
    for key in F:
        invalid = F.copy()
        del invalid[key]
        try:
            validate(invalid)
        except ValueError:
            continue
        raise ValueError("accepted missing pilot setting")
    # An undecided or reversed effect cannot validate a cheaper replacement.
    for decision in (-1, 0, 1):
        for same in (False, True):
            assert agreement(same, 1, decision) == (same and decision == 1)
            assert not agreement(same, 0, decision)
            assert not agreement(same, -1, decision)
    # If both weaker alternatives lose, the 20k side scores 4/4, not 0/4.
    for after,expected in ((0,4),(.5,2),(1,0)):
        forks = [dict(team=t, before=t, after=after, ply=1+t, plies=10,
                      old=[1,2], new=[1,3]) for t in (0,1)]
        sample = dict(deal=1,alternative=CHAMP,budget=N//2,champion_nodes=N,
                      nodes=N,plies=8,forks=forks)
        assert score("split",False,1,[sample]) == expected


def verify_series(method, label, stats):
    aa = label == "aa"
    path = OUT/f"{method}-{label}.jsonl"
    data = list(rows(path))
    first = F[label+"_seed"]
    n = stats["pairs"]
    if (not 0 < n <= len(data) <= P["aa_pairs" if aa else "cap"] or stats["seed"] != first
            or stats["source"] != digest(path) or len(data)-n != stats["surplus"]):
        raise ValueError("pilot count or digest")
    for i,r in enumerate(data):
        checked(r)
        if ((r["event"],r["seed"],r["surplus"]) != (i,first+i,i>=n)
                or score(method,aa,first+i,r["games"]) != r["bin"]):
            raise ValueError("bad paired sample")
    scores = [r["bin"] for r in data[:n]]
    expected = sequential("S", scores)
    if (any(stats[k] != v for k,v in expected.items()) or stats["elo"] != elo(scores)
            or aa and (n != P["aa_pairs"] or set(scores) != {2})):
        raise ValueError("LLR or zero control changed")
    return data[:n]


def cross_check(whole, split, aa):
    for w,s in zip(whole, split):
        g = w["games"][0]
        d, = s["games"]
        if any(g[k] != d[k] for k in ("deal","layouts","first")):
            raise ValueError("unmatched fresh deals")
        if aa and (g["result"] != d["result"] or g["plies"] != d["plies"]
                   or sum(r["compared"] for r in d["forks"]) != g["plies"]):
            raise ValueError("A/A prefix differs")
    # Replay examples with the separately built public target, excluding timing alone.
    target = ROOT/"build/forge.exe"
    examples = [(w,s) for w,s in zip(whole,split) if aa or w["bin"] > s["bin"]]
    if not aa and len(examples) < 3:
        examples = list(zip(whole,split))
    for w,row in examples[:1 if aa else 3]:
        new, = invoke(*job("split",aa,row["seed"]),exe=target)
        old, = row["games"]
        if any(old[k] != v for k,v in new.items() if k != "seconds"):
            raise ValueError("divergence replay changed")
        if aa:
            continue
        # The full 10k side and the baseline have identical prefixes up to its first deviation.
        baseline, = invoke("play",row["seed"],0,CHAMP,CHAMP,N,N,exe=target)
        if (baseline["plies"],baseline["result"]) != (old["plies"],old["result"]):
            raise ValueError("baseline continuation differs")
        for f in old["forks"]:
            weak = w["games"][1-f["team"]]
            moves = [(a["decision"],b["decision"]) for a,b in zip(baseline["turns"],weak["turns"])]
            i = next((i for i,(a,b) in enumerate(moves) if a["move"] != b["move"]),-1)
            if i != f["ply"] or i >= 0 and (moves[i][0]["move"],moves[i][1]["move"],
                    moves[i][0]["seat"]) != (f["old"],f["new"],f["seat"]):
                raise ValueError("not the first differing root")


def sensitivity(whole, split):
    # Unknown terminal scores receive zero for the 20k side. Keep the same deal prefix.
    pessimistic = []
    for row in split:
        game, = row["games"]
        penalty = sum(f["result"] == 4 for f in game["forks"])
        pessimistic.append(row["bin"]-penalty)
    common = min(len(whole),len(split))
    return dict(common=common, whole_score=sum(r["bin"] for r in whole[:common])/(4*common),
                split_score=sum(r["bin"] for r in split[:common])/(4*common),
                split_conservative=sequential("S",pessimistic),
                whole_conservative=sequential("S",[
                    r["bin"]-sum(g["result"] == 4 for g in r["games"]) for r in whole]))


def audit():
    os.environ["FG_DEADLINE"] = str(time.monotonic()+C["block_seconds"]-5)
    control = checked(one(CONTROL))
    historic = verify_controls(one(OLD)["stream"], control["stream"])
    if (control["checks"] != historic or not all(v["passed"] for v in historic.values())
            or control["source"] != digest(OLD)):
        raise ValueError("historical replay changed")
    series = {}
    for method in ("whole","split"):
        detail = checked(one(OUT/(method+".jsonl")))
        if (detail["control"] != digest(CONTROL) or
                not 0 < detail["aa"]["seconds"]+detail["double"]["seconds"] <= detail["seconds"] <= F[method+"_seconds"]):
            raise ValueError("stage budget or control")
        for label in ("aa","double"):
            series[method,label] = verify_series(method,label,detail[label])
    for label in ("aa","double"):
        cross_check(series["whole",label],series["split",label],label=="aa")
    result = checked(one(PILOT))
    if any(result[k] != v for k,v in summary().items()):
        raise ValueError("incorrect pilot report")
    blocks = [r for r in rows(OUT/"blocks.jsonl") if r["task"] == "funnel.py"]
    ok = ([r["action"] for r in blocks] == ["replay","whole","split"]
          and all(r["returncode"] == 0 and r["seconds"] <= 1200 for r in blocks)
          and sum(r["seconds"] for r in blocks) < C["max_lock_seconds"])
    return dict(gates=dict(configuration=True, controls=True, fresh_pairs=True, replay=True,
                           stop_rule=True, pilot_budget=ok), stage2=result["stage2"],
                sensitivity=sensitivity(series["whole","double"],series["split","double"]),
                pilot=digest(PILOT), spec=SPEC_HASH, program=metadata()["program"],
                whole=result["whole"]["pairs"], split=result["split"]["pairs"], saved=result["saved"])


if __name__ == "__main__":
    fixtures()
    result = audit()
    final = subprocess.run([sys.executable,"tests/forge/verify_fifth.py"],cwd=ROOT,
                           env=dict(os.environ,FG_RUN="rv2-cycle5"),capture_output=True,text=True,
                           timeout=C["block_seconds"])
    if final.returncode:
        sys.exit(final.stderr)
    result["cycle5"] = json.loads(final.stdout)
    result["gates"]["cycle5"] = all(result["cycle5"]["gates"].values())
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    sys.exit(0 if all(result["gates"].values()) else 1)

"""FG2 pilot. Fixed sentinels followed by two screens using the same fresh seed prefix."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time

from records import C, HOME, OUT, append, digest, invoke, metadata, rows
from measure import bins, elo, sequential
from stream import P, control_run, feed, verify_controls

# The pilot was recorded with LF. Windows Git may materialize CRLF after checkout.
SPEC = Path(__file__).with_name("funnel.json").read_bytes().replace(b"\r\n",b"\n")
SPEC_HASH = sha256(SPEC).hexdigest()
F = json.loads(SPEC)
CHAMP = "v51pack"
N = C["nodes"]
OLD = HOME/"rv2-hour4"/"sentinels.jsonl"
CONTROL = OUT/"replay.jsonl"
PILOT = OUT/"pilot.jsonl"


def validate(f):
    if (set(f) != {"schema", "aa_seed", "double_seed", "whole_seconds", "split_seconds"}
            or any(type(v) != int or v <= 0 for v in f.values()) or f["schema"] != 1
            or f["aa_seed"] + P["aa_pairs"] > f["double_seed"] or f["aa_seed"] <= 509150
            or not 110 < f["split_seconds"] <= 600 or not 110 < f["whole_seconds"] <= 1200
            or C["rules"] != "config/ruleset-selfplay-cw-v2.json" or N != 20000
            or (P["cap"], P["aa_pairs"], P["known_pairs"]) != (150, 10, 20)
            or [C["S"][k] for k in ("elo0","elo1","alpha_percent","beta_percent")] != [0,60,5,5]):
        raise ValueError("invalid pilot specification")


def agreement(same, whole, split):
    return same and whole == split == 1


def one(path):
    value, = rows(path)
    return value


def checked(r):
    if any(r[k] != v for k,v in metadata().items() if k != "revision") or r["spec"] != SPEC_HASH:
        raise ValueError("mixed configuration or binary")
    return r


def record(path, **data):
    append(path, [dict(data, spec=SPEC_HASH)])


def replay():
    if CONTROL.exists() or not invoke("fixtures")[0]["ok"]:
        raise ValueError("replay already exists or invalid champion")
    old = one(OLD)
    if old["champion"] != CHAMP or old["layout_hash"] != metadata()["layout_hash"]:
        raise ValueError("changed control")
    stream = control_run(CHAMP, True)
    checks = verify_controls(old["stream"], stream)
    record(CONTROL, event=0, seed=P["aa_seed"], source=digest(OLD), stream=stream, checks=checks)
    if not all(x["passed"] for x in checks.values()):
        raise ValueError("historical sentinel failed")
    print("replayed", len(stream["games"]), "seconds", round(stream["wall"], 2), flush=True)


def job(method, aa, seed):
    nb = N if aa else N//2
    if method == "whole":
        return "pair", seed, CHAMP, CHAMP, N, nb
    return "split", seed, CHAMP, nb


def score(method, aa, seed, data):
    """Orient both methods towards the stronger side. Never count two forks as two deals."""
    nb = N if aa else N//2
    if method == "whole":
        a,b = data
        if any((g["deal"],g["a_team"],g["A"],g["B"],g["nodes_a"],g["nodes_b"]) !=
               (seed,t,CHAMP,CHAMP,N,nb) for t,g in enumerate(data)):
            raise ValueError("wrong whole-game pairing")
        if aa and (a["turns"] != b["turns"] or a["result"] != b["result"]):
            raise ValueError("asymmetric A/A")
        return bins(data)[0]
    d, = data
    x,y = d["forks"]
    if ((d["deal"],d["alternative"],d["budget"],d["champion_nodes"]) != (seed,CHAMP,nb,N)
            or x["before"]+y["before"] != 1 or d["nodes"] <= 0):
        raise ValueError("invalid baseline")
    for team,r in enumerate((x,y)):
        if r["team"] != team or r["after"] not in (0,.5,1) or r["before"] not in (0,.5,1):
            raise ValueError("invalid fork score")
        if r["ply"] == -1:
            if (r["before"],d["result"],d["plies"]) != (r["after"],r["result"],r["plies"]):
                raise ValueError("unchanged arm was not paired")
        elif aa or r["old"] == r["new"] or not 0 <= r["ply"] < min(r["plies"],d["plies"]):
            raise ValueError("spurious divergence")
    return int(2+2*sum(r["before"]-r["after"] for r in (x,y)))


def series(method, aa):
    first = F["aa_seed" if aa else "double_seed"]
    cap = P["aa_pairs" if aa else "cap"]
    path = OUT / (method + ("-aa" if aa else "-double") + ".jsonl")
    if path.exists():
        raise ValueError("pilot already measured")
    pending, scores, verdict, count = {}, [], {}, 0
    started = time.monotonic()

    def finished():
        return bool(verdict.get("decision")) or len(scores) == cap

    def save(args, data, busy):
        nonlocal count
        pending[args[1]] = data, busy
        while first+count in pending:
            seed = first+count
            games,elapsed = pending.pop(seed)
            value = score(method, aa, seed, games)
            surplus = finished()
            if not surplus:
                scores.append(value)
                verdict.update(sequential("S", scores))
            record(path, event=count, seed=seed, games=games, busy=elapsed, bin=value, surplus=surplus)
            count += 1
            if count % 10 == 0:
                print(method, "aa" if aa else "double", count, round(time.monotonic()-started,1), flush=True)

    feed((job(method,aa,seed) for seed in range(first,first+cap)), save, finished)
    if pending or not scores or (aa and (len(scores) != cap or set(scores) != {2})):
        raise ValueError("incomplete pilot")
    return dict(**verdict, seed=first, seconds=time.monotonic()-started, source=digest(path),
                elo=elo(scores), surplus=count-len(scores))


def run(method):
    prior = checked(one(CONTROL))
    if not all(r["passed"] for r in prior["checks"].values()) or prior["source"] != digest(OLD):
        raise ValueError("missing controls or new program")
    start = time.monotonic()
    end = min(float(os.environ["FG_DEADLINE"]), start+F[method+"_seconds"]-3)
    os.environ["FG_DEADLINE"] = str(end)
    aa, double = series(method, True), series(method, False)
    record(OUT/(method+".jsonl"), event=0, seed=F["aa_seed"], aa=aa, double=double,
           seconds=time.monotonic()-start, control=digest(CONTROL))


def summary():
    whole, split = (checked(one(OUT/(m+".jsonl"))) for m in ("whole","split"))
    same = all(r["aa"]["pairs"] == P["aa_pairs"] and r["aa"]["elo"] == 0 for r in (whole,split))
    a,b = whole["double"],split["double"]
    accepted = agreement(same, a["decision"], b["decision"])
    transitions = Counter()
    truncated = changed = compared = 0
    for row in rows(OUT/"split-double.jsonl"):
        if row["surplus"]:
            continue
        game, = row["games"]
        for f in game["forks"]:
            compared += f["compared"]
            changed += f["ply"] >= 0
            truncated += 4 in (game["result"], f["result"])
            transitions[f'{int(2*f["before"])}->{int(2*f["after"])}'] += 1
    return dict(seed=F["double_seed"], event=0, same=same, stage2="keep" if accepted else "drop",
                whole=a, split=b, compared=compared, changed=changed, transitions=dict(transitions),
                truncated=truncated, saved=a["pairs"]-b["pairs"] if accepted else None,
                sources=[digest(OUT/(m+".jsonl")) for m in ("whole","split")])


if __name__ == "__main__":
    validate(F)
    if OUT.name != "rv2-hour5" or "FG_DEADLINE" not in os.environ:
        sys.exit("use FG_RUN=rv2-hour5 with tests/forge/block.py")
    metadata()
    if sys.argv[1:] == ["replay"]:
        replay()
    elif sys.argv[1:] in (["whole"], ["split"]):
        run(sys.argv[1])
        if sys.argv[1] == "split" and (OUT/"whole.jsonl").exists() and not PILOT.exists():
            record(PILOT, **summary())
    else:
        sys.exit("expected replay, whole or split")

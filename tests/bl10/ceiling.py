"""Sequential paired-deal oracle diagnostic. Never used as a player."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import sys
from time import monotonic

from study import ARMS, OUT, PLAN, config, digest, read, require, screen, stamp, store
from measure import distribution, elo, work
from series import allowance, path
from estimate import outcome, scores


def header(arm):
    p = read("probe")
    require(p["source"] == stamp() and p["dll"] == digest(OUT/"screen.dll") and
            p["config"] == config() and p["B_isolation"] == p["L_isolation"] == 16, "probe provenance")
    return dict(schema=PLAN["schema"], arm=arm, diagnostic_only=True, config=p["config"],
                source=p["source"], dll=p["dll"], probe=digest(OUT/"probe.json"))


def journal(arm, create=False):
    expected = header(arm)
    filename = OUT / ("oracle-"+arm+".jsonl")
    if not filename.exists() and create:
        with filename.open("x",encoding="utf8") as f:
            f.write(json.dumps(dict(**expected, commit=subprocess.check_output(
                ["git","rev-parse","HEAD"],text=True).strip()))+"\n")
    head, *blocks = [json.loads(s) for s in filename.read_bytes().splitlines()]
    require(len(head.pop("commit")) == 40 and head == expected, "changed screen")
    rows = []
    for i, block in enumerate(blocks):
        require(i == block["seq"] and len(block["games"]) == 2, "deal alignment")
        rows.extend(block["games"])
        require(path(rows, PLAN["cap"]) == block["look"], "changed look")
    return filename, rows


def pilot(rows):
    pairs = list(zip(rows[::2], rows[1::2]))[:PLAN["pilot"]]
    require(len(pairs)==PLAN["pilot"] or path(rows, PLAN["cap"])["verdict"]!="pending", "short pilot")
    q = [[int(2*sum(scores(r,r["team"])[bound] for r in pair)) for pair in pairs] for bound in (0,1)]
    return [distribution(units, PLAN["cap"]) for units in (q if q[0]!=q[1] else q[:1])]


def report(arm, rows):
    d = path(rows,PLAN["cap"])
    stats = work(rows,65536)
    require(all(0 <= r["top_B"] <= 65536 and
                (arm=="B") == (r["nodes_B"]>0) for r in rows), "B work")
    labels = [outcome(r, r["team"]) for r in rows]
    transitions = Counter(a+"->"+b for a,b in zip(labels[::2],labels[1::2]))
    score = [d[key]/(4*d["n"]) for key in ("lo","hi")]
    return dict(**d, stats=stats, transitions=transitions, score=score, elo=[elo(p) for p in score],
                B_nodes=sum(r["nodes_B"] for r in rows), B_depth2=sum(r["full_B"] for r in rows),
                B_peak=max(r["top_B"] for r in rows), pilot=pilot(rows),
                wdl=[labels.count(k) for k in ("win","draw","loss","truncated")])


def append(pool, game, arm, rows, filename, target, start):
    d = path(rows,PLAN["cap"])
    while d["verdict"]=="pending" and d["n"]<target and monotonic()-start<800:
        n = d["n"]
        k = allowance(n,d["lo"],d["hi"],min(PLAN["cap"],target),PLAN["threads"]//2)
        tasks = [(ARMS.index(arm), i, team) for i in range(n,n+k) for team in range(2)]
        batch = list(pool.map(game,tasks))
        for j in range(k):
            pair = batch[2*j:2*j+2]
            rows.extend(pair)
            d = path(rows,PLAN["cap"])
            with filename.open("a",encoding="utf8") as f:
                f.write(json.dumps(dict(seq=n+j,games=pair,look=d))+"\n")
        print(arm, d, round(monotonic()-start,1), flush=True)
    return d


def run(mode):
    require(mode in ("pilot","screen"),"stage")
    start = monotonic()
    game = screen(OUT/"screen.dll")
    with ThreadPoolExecutor(PLAN["threads"]) as pool:
        for arm in ARMS:
            filename, rows = journal(arm,mode=="pilot")
            if mode=="screen":
                trial = pilot(rows)
                require(any(p["forecast"]["p_undecided"]<1-1e-10 for p in trial), "unreachable pilot")
            d = append(pool, game, arm, rows, filename, PLAN["cap" if mode=="screen" else "pilot"],start)
            if d["verdict"]=="pending" and d["n"]<PLAN["pilot" if mode=="pilot" else "cap"]:
                print("Block limit, resume this stage",flush=True)
                return
            result = report(arm,rows)
            result.update(ledger=digest(filename), diagnostic_only=True)
            store(mode+"-"+arm,result)
            print(json.dumps(result),flush=True)


if __name__=="__main__":
    run(sys.argv[1])

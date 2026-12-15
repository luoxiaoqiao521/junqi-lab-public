"""Continue the accepted DO2 pilot. Reuse D1's ordered stop and score accounting."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import monotonic

from run import HERE, ROOT, WORK, PLAN, build, digest, require, stamp, validate
from audit import check_work, local
from probe import counters
from estimate import outcome
from screen.series import allowance, check_stops, path, summary
from measure import llr

CAP = PLAN["screen_cap"]
START = PLAN["pilot_seed"]
JOURNAL = WORK/"continuation.jsonl"
PILOT = json.loads((HERE/"evidence.json").read_bytes())["pilot"]
# d819d54 vs the same source plus one six-line CLI branch in match.cpp.
SOURCE = "98c93474978e5797294ed8f1f6968e9f5fb0d4e680ac5f980a99f3e180927e3d"
PILOT_SOURCE = "e3de8d18490d2caeff2457aaa4dbf7bed6773fc62f64e2af3129a9dc6f49852a"


def header():
    validate()
    check_stops()
    require(stamp("match")==SOURCE and PILOT["source"]==PILOT_SOURCE, "frozen search or continuation drift")
    cert = sha256((HERE/"evidence.json").read_bytes().replace(b"\r\n",b"\n")).hexdigest()
    require(cert=="b0075b114ad547c77ffe60d8b159cff1b79bb9f091348fabccc7176111368b6d", "pilot certificate")
    driver = sha256()
    for p in (Path(__file__),ROOT/"tests/do1/screen/series.py"):
        driver.update(p.read_bytes().replace(b"\r\n",b"\n"))
    return dict(schema="DO2-screen-1", source=SOURCE, pilot_source=PILOT_SOURCE, prefix=PILOT["ledger"],
                driver=driver.hexdigest(), metadata=PILOT["metadata"], seed=START, dealer="v5::deal",
                nodes=PLAN["nodes"], elo=[0,60], alpha=.05, beta=.05, unit="deal", cap=CAP)


def prefix():
    require(check_work("pilot",PILOT,PILOT["metadata"]), "missing original pilot journal")
    rows = local("pilot",PILOT)
    look = path(rows,CAP)
    require(look==dict(n=20,lo=70,hi=70,llr=[llr(20,70)]*2,verdict="pending"),"pilot sequence")
    require(allowance(20,70,70,CAP,5)==5, "earliest crossing")
    return rows


def extend(rows, games):
    n = len(rows)//2
    require(len(games)==2 and all(r["seed"]==START+n and r["deal"]==n for r in games),"deal sequence")
    for r in games:
        require(0<r["max_nodes"]<=PLAN["nodes"] and 0<r["d1"]["max_ms"]<=PLAN["max_ms"] and
                0<=r["depth2"]<=r["d1"]["n"], "work guard")
    rows.extend(games)
    return path(rows,CAP)  # also rejects every deal after a boundary


def replay(head):
    rows = prefix()
    if JOURNAL.exists():
        original,*blocks = map(json.loads,JOURNAL.read_bytes().splitlines())
        require(original==head, "continuation header")
        for block in blocks:
            require(block["seq"]==len(rows)//2 and len(block["exe"])==64, "journal order")
            require(extend(rows,block["games"])==block["look"], "changed look")
    return rows


def certificate(head,rows):
    result = summary(rows,CAP,PLAN["nodes"])
    require(result["verdict"]!="pending", "incomplete series")
    result["stats"].pop("vs_zero_changed")
    result["stats"].update(counters(rows))
    labels = [outcome(r,r["team"]) for r in rows]
    pairs = [labels[i:i+2] for i in range(0,len(rows),2)]
    nonwins = [dict(deal=r["deal"]+1, seed=r["seed"], team=r["team"], ply=r["plies"],
                    outcome=label, end_reason=r["end_reason"])
               for r,label in zip(rows,labels) if label!="win"]
    return dict(**result, header=head, ledger=digest(JOURNAL), pairs=pairs, nonwins=nonwins,
                previous=path(rows[:-2],CAP)["llr"], ablation="skipped_stage_1")


def run():
    start = monotonic()
    head = header()
    rows = replay(head)
    decision = path(rows,CAP)
    print("Starting look",decision,flush=True)
    if decision["verdict"]=="pending":
        exe = build("match")
        binary = digest(exe)
        if not JOURNAL.exists():
            with JOURNAL.open("x",encoding="utf8") as f:
                f.write(json.dumps(head)+"\n")

        def pair(index):
            result = subprocess.run([exe,"screen",str(index)],cwd=ROOT,check=True,timeout=300,stdout=subprocess.PIPE)
            meta,*games = map(json.loads,result.stdout.splitlines())
            require(meta==head["metadata"],"isolation or runtime configuration")
            return games

        with ThreadPoolExecutor(PLAN["workers"]) as pool:
            while decision["verdict"]=="pending" and monotonic()-start<800:
                n = decision["n"]
                k = allowance(n,decision["lo"],decision["hi"],CAP,PLAN["workers"])
                for games in pool.map(pair,range(n,n+k)):
                    decision = extend(rows,games)
                    block = dict(seq=decision["n"]-1, exe=binary, games=games, look=decision)
                    with JOURNAL.open("a",encoding="utf8") as f:
                        f.write(json.dumps(block)+"\n")
                    print(decision,flush=True)
        require(digest(exe)==binary and head==header(), "binary or source drift")
    if decision["verdict"]=="pending":
        print("CPU block finished. Resume from the journal.")
        return
    require(replay(head)==rows, "journal replay")
    result = certificate(head,rows)
    (WORK/"screen.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result))


if __name__=="__main__":
    run()

"""Check DO2's frozen pilot, ordered continuation and first stopping boundary."""
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"do2"))
from run import HERE, PLAN, build, digest, execute, require, stamp
from audit import check_trigger, check_work
from measure import BOUND, check_frozen, llr
from formal import CAP, JOURNAL, PILOT_SOURCE, SOURCE, START, certificate, header, replay


def check_series(result):
    head=header()
    require(result["header"]==head and result["ablation"]=="skipped_stage_1", "formal header")
    require(20<result["n"]==len(result["pairs"])<=result["cap"]==CAP, "formal size")
    labels=("win","draw","loss","truncated")
    seen=Counter()
    nonwins=[]
    verdict="pending"
    current=[0,0]
    for n,pair in enumerate(result["pairs"],1):
        require(len(pair)==2 and verdict=="pending" and all(x in labels for x in pair), "pair after stop")
        seen.update(pair)
        nonwins.extend((n,START+n-1,t,label) for t,label in enumerate(pair) if label!="win")
        lo=2*seen["win"]+seen["draw"]
        hi=lo+2*seen["truncated"]
        previous,current=current,[llr(n,lo),llr(n,hi)]
        if n==20:
            require([seen[x] for x in labels]==[35,0,5,0] and lo==hi==70, "pilot prefix")
        if current[0]>=BOUND:
            verdict="accept"
        elif current[1]<=-BOUND:
            verdict="reject"
        elif n==CAP:
            verdict="undecided"
    require(verdict==result["verdict"]!="pending" and current==result["llr"] and
            previous==result["previous"] and [lo,hi]==[result["lo"],result["hi"]]
            and result["score"]==[lo/(4*n),hi/(4*n)] and [seen[x] for x in labels]==result["wdl"],"first boundary")
    require(nonwins==[(r["deal"],r["seed"],r["team"],r["outcome"]) for r in result["nonwins"]]
            and all(0<r["ply"]<=result["max_plies"] and r["end_reason"]>0 for r in result["nonwins"]),
            "non-win identifiers")
    s=result["stats"]
    require(0<s["max_nodes"]<=PLAN["nodes"] and 0<s["d1"]["avg_ms"]<=s["d1"]["max_ms"]<=PLAN["max_ms"]
            and 0<s["gate"]["avg_ms"]<=s["gate"]["max_ms"] and s["depth2"]<=s["d1"]["n"]
            and (s["d1"]["n"]+s["gate"]["n"])/(2*n)==result["mean_plies"],"work or time")
    if JOURNAL.exists():
        require(certificate(head,replay(head))==result,"full ledger differs")
    return JOURNAL.exists()


def verify():
    record=HERE/"evidence.json"
    report=json.loads(record.read_bytes())
    source=stamp("match")
    require(report["measurement"]=={p.name:digest(p) for p in (HERE/"pilot.py",HERE/"probe.py")},
            "measurement driver drift")
    require(report["prototype"]["source"]=="4b8e8e9b24a4cfd5c6c64ef531792d17a1d4a7c256f3bf46c06b867721f0f1cf",
            "step zero prototype at db8c8dd")
    require(report["probe"]["source"]==report["pilot"]["source"]==PILOT_SOURCE and source==SOURCE
            and report["probe"]["exe"]==report["pilot"]["exe"],"candidate code changed")
    exe=build("match")
    meta,=execute(exe,"test")
    require(meta["isolation"]==16 and meta["uniform"]==0 and meta["training"]+meta["purged"]==1615
            and 0<meta["families"]<=meta["purged"]<1615, "native checks")
    local={"trigger":check_trigger(report["trigger"])}
    for stage in ("prototype","probe","pilot"):
        require(report[stage]["stage"]==stage,"stage label")
        local[stage]=check_work(stage,report[stage],meta)
    probe=report["probe"]["probe"]
    pilot=report["pilot"]["pilot"]
    check_frozen(dict(probe=probe,pilot=pilot),PLAN)
    require(probe["vs_uniform_changed"]==1 and 0<probe["vs_uniform_value"]<=200 and
            probe["nodes"]==report["prototype"]["probe"]["nodes"] and
            pilot["proof_calls"]>=pilot["proof_moves"] and pilot["depth2"]<=pilot["d1"]["n"],
            "paired work or hook")
    screen=HERE/"screen.json"
    final=json.loads(screen.read_bytes())
    local["screen"]=check_series(final)
    print(json.dumps(dict(gates=dict(configuration=True,isolation=True,double_open=True,
                                   trigger=True,cost=True,pilot=True,screen=True,nonwins=True),
                          ablation=final["ablation"],metadata=meta,source=source,certificate=digest(screen),
                          replayed=local,wdl=final["wdl"],deals=final["n"],llr=final["llr"],
                          verdict=final["verdict"],candidate_ms=final["stats"]["d1"],
                          opponent_ms=final["stats"]["gate"])))


if __name__=="__main__":
    verify()

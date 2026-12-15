"""One bounded pilot. Refuse formal games and start only after the cost checks."""
from concurrent.futures import ThreadPoolExecutor
import json
from time import perf_counter
from run import HERE, WORK, PLAN, build, digest, execute, ledger, require, stamp
from probe import cost, counters
from audit import check_trigger, check_work
from measure import check_frozen, pilot


def run():
    trigger,prototype = [json.loads((WORK/f"{name}.json").read_bytes()) for name in ("trigger","prototype")]
    check_trigger(trigger)
    check_work("prototype",prototype,prototype["metadata"])
    source=stamp("match")
    exe=build("match")
    weighted=cost("probe",exe)
    meta=weighted["metadata"]
    require(meta==dict(prototype["metadata"],uniform=0) and weighted["probe"]["vs_uniform_value"]>0,
            "different split or inactive weighting")
    check_work("probe",weighted,meta)
    (WORK/"probe.json").write_text(json.dumps(weighted,indent=2)+"\n",encoding="utf8")
    print("Candidate",json.dumps(weighted),flush=True)
    start=perf_counter()
    n=PLAN["pilot_deals"]
    width=n//PLAN["workers"]
    require(width>0 and n%width==0 and source==stamp("match") and weighted["seconds"]<300,
            "batch configuration or insufficient time remaining in the CPU block")
    def block(i):
        header,*rows=execute(exe,"pilot",i,i+width)
        require(header==meta,"pilot split")
        return rows
    games=[]
    with ThreadPoolExecutor(PLAN["workers"]) as pool:
        for rows in pool.map(block,range(0,n,width)):
            games.extend(rows)
            print("Deals",len(games)//2,flush=True)
    header=dict(schema=PLAN["schema"],source=source,exe=digest(exe),metadata=meta,
                stage="pilot",dealer="v5::deal")
    journal=ledger("pilot",header,[dict(seq=i,**r) for i,r in enumerate(games)])
    result=pilot(games,PLAN)
    result.update(counters(games))
    trial=dict(**header,pilot=result,ledger=journal,seconds=perf_counter()-start)
    check_work("pilot",trial,meta)
    check_frozen(dict(probe=weighted["probe"],pilot=result),PLAN)
    require(source==stamp("match"),"source drift")
    output=dict(trigger=trigger,prototype=prototype,probe=weighted,pilot=trial,
                measurement={p.name:digest(p) for p in (HERE/"pilot.py",HERE/"probe.py")})
    (WORK/"evidence.json").write_text(json.dumps(output,indent=2)+"\n",encoding="utf8")
    print(json.dumps(trial))


if __name__=="__main__":
    run()

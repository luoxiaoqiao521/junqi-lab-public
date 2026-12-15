"""Step zero uses the specified uniform ablation before fitting a public policy."""
from run import PLAN, WORK, build, digest, execute, json, ledger, perf_counter, require, stamp
from measure import probe


def counters(rows):
    keys=["partner_turns","partner_children","partner_active"]
    if "vs_uniform_changed" in rows[0] and "probe" in rows[0]:
        keys.extend(["vs_uniform_changed","vs_uniform_value"])
    return {k:sum(r[k] for r in rows) for k in keys}


def cost(stage,exe):
    start=perf_counter()
    meta,*rows=execute(exe,stage)
    require(meta["isolation"]==16 and meta["uniform"]==int(stage=="prototype"),"wrong arm")
    require([r["seed"] for r in rows]==[PLAN["probe_seed"]+i for i in range(len(rows))],"probe seeds")
    result=probe(rows,PLAN)
    result.update(counters(rows))
    require(result["partner_active"]>0,"no partner children")
    header=dict(schema=PLAN["schema"],source=stamp("match"),exe=digest(exe),metadata=meta,
                stage=stage,dealer="v5::deal")
    return dict(**header,probe=result,seconds=perf_counter()-start,
                ledger=ledger(stage,header,[dict(seq=i,**r) for i,r in enumerate(rows)]))


if __name__=="__main__":
    data=cost("prototype",build("match"))
    (WORK/"prototype.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(data))

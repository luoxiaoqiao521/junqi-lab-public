"""Run under the machine CPU lock. Rebuild checks, never replay a human game by default."""
import ctypes as ct
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if not sys.flags.isolated:
    sys.exit(subprocess.call([sys.executable,"-I","-B",*sys.argv]))
sys.path.insert(0,str(ROOT/"tests/bl10"))
from study import ARMS, HERE, PLAN, build, config, digest, read, require, store
from blocks import check_ceiling, RANGES, SOURCES, source_hash
from ceiling import journal, report
from measure import llr, BOUND
from series import allowance
from metrics import collect, load, metrics, interval, np
from tables import render, ordered


def controls():
    for n in range(PLAN["cap"]):
        for units in range(4*n+1):
            if abs(llr(n,units))>=BOUND:
                continue
            batch = allowance(n,units,units,PLAN["cap"],PLAN["threads"]//2)
            require(1<=batch<=PLAN["cap"]-n and all(llr(n+j,units)>-BOUND and
                    llr(n+j,units+4*j)<BOUND for j in range(1,batch)), "look-ahead")
    rows = []
    for n in (1,3):
        # Two games, unequal numbers of predictions. Resample the whole
        # game. Every paired L-B contrast is exactly 1.
        cells = [[9,0,0,1,1,n,n*n,n*n+n,n],[11,0,1,0,1,n,n,n,n]]
        rows.append(dict(arm="BL",contacts=0,queries=0,sampled=n,cells=cells))
    result = metrics(rows)
    require(result["weighted"]["B"]==[2.5,1.,3.] and result["weighted"]["delta"]==[1.,1.,1.]
            and result["pair"]["delta"]==[1.,1.,1.] and interval(np.ones(2),np.zeros(2)) is None,
            "bootstrap controls")
    lib = ct.CDLL(str(build("controls")))
    with ThreadPoolExecutor(1) as pool:
        require(pool.submit(lib.bl_controls).result()==1,"native isolation, cause tags or Q parity")
    stride = read("probe")["stride"]
    for row in load(4):
        count = lib.bl_expected_samples(row["seq"],row["plies"],stride)
        require(len(row["missing"])==8 and min(row["missing"])>=0 and
                row["sampled"]+sum(row["missing"])==count,"lost archive sample")


def screens():
    check_ceiling()
    result = {}
    for arm in ARMS:
        _,rows = journal(arm)
        r = read("screen-"+arm)
        p = read("pilot-"+arm)
        prefix = rows[:2*PLAN["pilot"]]
        require(all(p[k]==v for k,v in report(arm,prefix).items()),"pilot prefix")
        seeds = [row["seed"] for row in rows[::2]]
        low = PLAN["seeds"][arm]
        require(sorted(set(seeds))==seeds and low<=seeds[0]<=seeds[-1]<low+20000,"deal range")
        require(r["diagnostic_only"] and r["stats"]["depth2"]==r["stats"]["d1"]["n"]
                and (arm!="B" or r["B_depth2"]==r["stats"]["gate"]["n"]),"horizon mismatch")
        result[arm] = {k:r[k] for k in ("n","wdl","verdict","llr","ledger")}
    return result


def verify(write):
    cfg = config()
    controls()
    b0 = screens()
    data = collect()
    text = render(data)
    table = HERE/"TABLES.md"
    if write:
        table.write_text(text,encoding="utf8")
        store("metrics",data)
    require(table.read_text(encoding="utf8")==text and read("metrics")==data, "table drift")
    result = dict(gates=dict(config=True,isolation=True,oracle=True,DO1=True,archive=True,
                             causes=True,paired=True,bootstrap=True,tables=True),
                  oracle_hindsight=b0, source=source_hash(SOURCES), tables=source_hash([table]),
                  rules=cfg["rule"],observation=cfg["observation"],weights=cfg["weights"],
                  blocks=[digest(ROOT/f"data/derived/bl10/group-{i}/block-000000.bin") for i in range(len(RANGES))])
    for key,panel in data.items():
        c = panel["cells"]
        require(c["endpoint"]["n"]==4*panel["totals"]["contacts"] and c["revealed"]["n"]>0
                and c["weighted"]["weight"]>0 and c["pair/change/1"]["games"]>1,"empty panel")
        top = ordered(c)[0]
        result[key] = dict(**panel["totals"], games=panel["games"], missing=panel["missing"], ranks=c["ranks"]["n"],
                           changed=c["pair/change/1"]["n"], difference=c["pair"]["delta"],
                           top=top, share=c[top]["share"],frequency=c[top]["frequency"])
    store("verification",result)
    print(json.dumps(result, allow_nan=False))


if __name__=="__main__":
    require(sys.argv[1:] in ([],["--collect"]),"usage: [--collect]")
    verify(bool(sys.argv[1:]))

"""Run native mirrored games with one durable receipt per leg."""
from wave9_core import WORK,POST,JOINT
from wave9_prompt import V7
from wave6_schedule import ROSTER,manifest
from wave7_candidate import PLAYER
from wave5_tables import ENGINE
from serial_worker import ROOT,read,write_receipt
import wave4_arena_runtime as arena

REG=dict(v7=V7,v6=ROSTER["prompt"],v3=ROSTER["balanced"],atomic=PLAYER,post=POST,joint=JOINT)


def tables(source):
    if source=="dev":return manifest("dev")
    folder=ROOT/"build/wave8"
    rows=read(folder/"geometry.json")["lock"]
    items=[(r["table"],r["group"],folder/"real_geom_openings"/f'{r["table"]:02}.txt') for r in rows]
    assert [arena.fingerprint(p) for _,_,p in items]==[r["sha256"] for r in rows]
    return items


def core_ok():
    alt=WORK/"collateral.json"
    return read(WORK/"gate-post.json")["passed"] or (alt.is_file() and read(alt)["passed"])


def batch(stage):
    _,mode,source,candidate,opponent,start,stop=stage.split("-")
    if candidate=="post" and not core_ok():return False
    if candidate=="joint" and not (core_ok() and read(WORK/"gate-joint.json")["passed"]):return False
    if candidate=="v7" and not read(WORK/"v7.json")["passed"] and int(stop)>1:return False
    arena.SCRIPTS.update(REG)
    folder=WORK/"arena"/f"{mode}-{source}-{candidate}-{opponent}"
    folder.mkdir(exist_ok=True,parents=True)
    for i,group,path in tables(source)[int(start):int(stop)]:
        for team in (0,1):
            dest=folder/f"{i:02}-{team}.json"
            roster=[candidate if s%2==team else opponent for s in range(4)]
            signature=[arena.fingerprint(REG[x]) for x in roster]
            if dest.exists():
                prev=read(dest)
                assert prev["players"]==signature and prev["opening"]==arena.fingerprint(path)
                if prev["game"]["result"]["kind"]=="technical":raise ValueError("existing technical failure")
                continue
            g=arena.match(ENGINE,folder,path,mode,i%4,i+1,roster,versions=(1,2,1,2))
            write_receipt(dest,dict(profile=mode,source=source,table=i,group=group,team=team,first=i%4,
                          opening=arena.fingerprint(path),players=signature,game=g))
            if g["result"]["kind"]=="technical":raise ValueError("technical loss in archived leg")
    return True

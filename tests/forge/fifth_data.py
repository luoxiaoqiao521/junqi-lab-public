"""Immutable cycle-five settings and append-only local evidence, separate from the pilot."""
from hashlib import sha256
import json
import os
from pathlib import Path
import time

from records import C, HOME, OUT, ROOT, append, digest, invoke, metadata, rows
from funnel import CHAMP, N, P, one

SPEC = Path(__file__).with_name("fifth.json").read_bytes().replace(b"\r\n",b"\n")
F = json.loads(SPEC)
STUDY = ROOT/"tests/fgr0/study.json"
S = json.loads(STUDY.read_bytes())
HASH = sha256(SPEC+STUDY.read_bytes().replace(b"\r\n",b"\n")).hexdigest()
NAMES = F["names"]
PILOT = HOME/"rv2-hour5"
OLD = HOME/"rv2-hour4"
PANEL = OLD/"bank.jsonl"
LEDGER = OUT/"stages.jsonl"


def validate(f):
    keys = """schema names opportunities defendable gain_elo guard_radius bomb_radius bomb_plies bomb_percent
              rail_radius race_first futility_pairs futility_elo screen_seed bundle_seed seconds bank_sha256
              dev_sha256 sealed_sha256 pilot_sha256""".split()
    caps = dict(ceiling=120,panel=180,controls=1200,screen=1200,confirm=1200,sealed=180)
    if (set(f)!=set(keys) or f["schema"]!=1 or f["names"]!=["Guard","Bomb","Rail"]
            or f["opportunities"]!=[38,32,26] or f["defendable"]!=153
            or any(type(f[k])!=int or f[k]<=0 for k in ("gain_elo","guard_radius","bomb_radius","bomb_plies",
                                                        "bomb_percent","rail_radius","screen_seed","bundle_seed"))
            or (f["futility_pairs"],f["futility_elo"])!=(20,-20) or f["race_first"]!=20
            or f["screen_seed"]<=601150 or f["screen_seed"]+3*P["seed_stride"]>f["bundle_seed"]
            or not 0<f["bomb_percent"]<100 or not 1<=f["bomb_plies"]<=8
            or set(f["seconds"])!=set(caps) or any(not 0<f["seconds"][k]<=v for k,v in caps.items())
            or any(len(f[k])!=64 for k in keys if k.endswith("_sha256"))
            or (S["per_cycle"],S["cycles"],P["cap"],N)!=(150,8,150,20000)
            or C["rules"]!="config/ruleset-selfplay-cw-v2.json" or C["round2"]["roots"]!=200
            or any([C[k][x] for x in ("elo0","elo1","alpha_percent","beta_percent")]!=[0,v,5,5]
                   for k,v in (("S",60),("C",20)))):
        raise ValueError("invalid cycle-five settings")


def save(path, **values):
    append(path,[dict(values,fifth_hash=HASH)])


def check(row):
    if row["fifth_hash"]!=HASH or any(row[k]!=v for k,v in metadata().items() if k!="revision"):
        raise ValueError("changed experiment inputs")
    return row


def stage(label):
    return check(one(OUT/(label+".jsonl")))


def run_stage(label, action):
    path = OUT/(label+".jsonl")
    if path.exists():
        raise ValueError("completed stage cannot be reopened")
    prior = list(rows(LEDGER))
    for i,r in enumerate(prior):
        if check(r)["event"]!=i or r["source"]!=digest(OUT/(r["stage"]+".jsonl")):
            raise ValueError("broken stage chain")
    previous = sum(r["seconds"] for r in prior)+sum(r["seconds"] for r in rows(PILOT/"blocks.jsonl"))
    start = time.monotonic()
    original = os.environ["FG_DEADLINE"]
    if label.startswith("carry-"):
        previous = 0  # a new cycle has its own allowance
    limit = min(float(original)-start,F["seconds"]["confirm" if label.startswith("carry-") else label],
                C["max_lock_seconds"]-previous)
    if limit<5 or (HOME/"PAUSE").exists():
        raise ValueError("measurement window closed")
    os.environ["FG_DEADLINE"] = str(start+limit-2)
    try:
        result = action()
    finally:
        os.environ["FG_DEADLINE"] = original
    elapsed = time.monotonic()-start
    if elapsed>limit:
        raise TimeoutError("stage budget")
    save(path,**result,seconds=elapsed,event=len(prior))
    save(LEDGER,event=len(prior),seed=result["seed"],stage=label,seconds=elapsed,source=digest(path))
    print(label,round(elapsed,3),"seconds",flush=True)


def verdict(scores, bundle=False):
    row, = invoke("bundle5" if bundle else "screen5",stdin=" ".join(map(str,scores)))
    return row


def fixtures():
    validate(F)
    for key in F:
        bad = F.copy()
        del bad[key]
        try:
            validate(bad)
        except ValueError:
            continue
        raise ValueError("missing setting accepted")
    low = [0,4]*9+[0]
    if (verdict(low)["futile"] or not verdict(low+[0])["futile"] or verdict(low+[4])["futile"]
            or verdict([4]*150,True)["decision"]!=1 or verdict([2]*150,True)["decision"]!=-1
            or verdict([0,4]*600,True)["pairs"]!=1200 or not invoke("fixtures")[0]["ok"]):
        raise ValueError("fifth gate fixtures failed")

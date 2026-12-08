"""Fit geometry on the R768 fitting split and construct a separate stress panel."""
from collections import Counter
from itertools import combinations
from pathlib import Path
import random,subprocess
from serial_compact_public_value import FROZEN
from serial_worker import ROOT,read,write_receipt
from wave4_arena_runtime import fingerprint,fixture
from wave5_tables import ENGINE,family_identity
from wave6_schedule import manifest
from arena_runner import Peer

WORK=ROOT/"build/wave8"
NODES=[n for n in range(30) if n not in (6,8,12,16,18)]
STOCK=(1,3,2,3,3,3,2,2,2,2,1,1)
PATTERNS=[(h,*m) for h in (26,28) for m in combinations([n for n in range(20,30) if n!=h],3)]


def seats(path):
    deck=list(map(int,path.read_text(encoding="utf8").split()))
    if len(deck)!=100:raise ValueError("expected 100 ranks")
    return [dict(zip(NODES,deck[i:i+25],strict=True)) for i in range(0,100,25)]


def shape(row):
    h=next(n for n in (26,28) if row[n]==0)
    return (h,*sorted(n for n in NODES if row[n]==1))


def stats(rows):
    fake=Counter(row[54-shape(row)[0]] for row in rows)
    patterns=Counter(shape(row) for row in rows)
    reflected=Counter()
    for (h,*m),n in patterns.items():
        key=tuple(sorted(5*(x//5)+4-x%5 if h==28 else x for x in m))
        reflected[key]+=n
    corners=sum(row[i]==3 for row in rows for i in (0,4))
    return dict(seats=len(rows),corner_engineers=corners,corner_slots=2*len(rows),all_engineers=3*len(rows),
                front_engineers=[sum(r[i]==3 for r in rows) for i in range(5)],fake=dict(fake),
                top5_flag_relative=sum(v for _,v in reflected.most_common(5)),
                top5_absolute_joint=sum(v for _,v in patterns.most_common(5)),
                top5_absolute_mines=sum(v for _,v in Counter(tuple(s[1:]) for s in map(shape,rows)).most_common(5)),
                top_relative=[[list(k),n] for k,n in reflected.most_common(5)])


def learn(rows):
    byslot=[[sum(row[n]==r for row in rows) for r in range(12)] for n in range(30) if n in NODES]
    cnt=Counter(shape(row) for row in rows)
    return dict(nodes=NODES,counts=byslot,shape_counts=[cnt[p] for p in PATTERNS],n=len(rows))


def generate_seat(rng,prior,donors):
    for _ in range(100):
        donor=rng.choice(donors)
        h,*m=shape(donor)
        row={h:0,54-h:donor[54-h],**dict.fromkeys(m,1)}
        left=list(STOCK)
        for r in row.values():left[r]-=1
        free=[n for n in NODES if n not in row]
        rng.shuffle(free)
        free.sort(key=lambda n:(n>=5,n not in (0,4)))
        for n in free:
            ranks=[r for r in range(2,12) if left[r] and not (n<5 and r==2 or n in (0,4) and r==3)]
            if not ranks:break
            c=prior["counts"][NODES.index(n)]
            r=rng.choices(ranks,weights=[(c[r]+.5)*left[r]/STOCK[r] for r in ranks])[0]
            row[n]=r
            left[r]-=1
        if sum(left)==0:return [row[n] for n in NODES]
    raise ValueError("could not draw a legal arrangement")


def prepare():
    WORK.mkdir(parents=True,exist_ok=True)
    groups={k:[FROZEN/k/f'{r["table"]:02d}.txt' for r in read(FROZEN/(k+"-list.json"))] for k in ("fit","dev")}
    training=[s for p in groups["fit"] for s in seats(p)]
    dev=[s for p in groups["dev"] for s in seats(p)]
    assert len(training)==160 and len(dev)==36 and len(PATTERNS)==168
    prior=learn(training)
    write_receipt(WORK/"prior.json",prior)
    folder=WORK/"real_geom_openings"
    folder.mkdir(exist_ok=True)
    old=[p for _,_,p in manifest("fresh")]
    known={family_identity(p) for p in groups["fit"]+groups["dev"]+old}
    lock=[]
    for i in range(24):
        seed=916801+i
        rng=random.Random(seed)
        path=folder/f"{i:02d}.txt"
        data="".join(" ".join(map(str,generate_seat(rng,prior,training)))+"\n" for _ in range(4)).encode()
        if path.exists() and path.read_bytes()!=data:raise ValueError("geometry lock drift")
        if not path.exists():path.write_bytes(data)
        identity=family_identity(path)
        if identity in known:raise ValueError("duplicate layout family")
        known.add(identity)
        p=Peer(fixture(ENGINE,"match","dark",path,i%4,1),folder)
        try:assert p.exchange()["first_actor"]==i%4
        finally:p.close()
        lock.append(dict(table=i,group=i,first=i%4,seed=seed,sha256=fingerprint(path)))
    generated=[s for i in range(24) for s in seats(folder/f"{i:02d}.txt")]
    geo=stats(generated)
    assert geo["corner_engineers"]==0 and set(geo["fake"]).issubset({1,4,5})
    result=dict(fit=stats(training),dev=stats(dev),descriptive=stats(training+dev),geometry=geo,
                old_fresh=stats([s for p in old for s in seats(p)]),lock=lock,prior=fingerprint(WORK/"prior.json"))
    write_receipt(WORK/"geometry.json",result)
    return result

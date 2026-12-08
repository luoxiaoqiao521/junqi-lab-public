"""Locked Wave 6 roster, cohort, arena and paired scorecard."""
from collections import Counter, defaultdict
import subprocess

from serial_worker import ROOT, read, write_receipt
from wave4_arena_runtime import fingerprint
from wave4_scorecard import mirror, points, summary
from wave5_tables import ENGINE, WORK as WAVE5, family_identity, oracle_openings
import wave4_arena_runtime as arena

WORK=ROOT/"build/wave6"
PLAYERS=WORK/"players"
FRESH=WORK/"fresh"
LOCK=FRESH/"layout-lock.json"
GATE=WORK/"gate.json"
CASES=WORK/"arena"
POOL=("balanced","fortress","route")
STANDALONE_RIVALS=("v5-gen","race-frozen","balanced")
ROSTER={
    "balanced":ROOT/"build/private/grandmaster_v3.py",
    "v5-gen":ROOT/"build/wave4/players/challenger_v5_gen.py",
    "race-frozen":ROOT/"build/wave4/players/codex_route_race.py",
    "fortress":PLAYERS/"v3_fortress.py",
    "route":PLAYERS/"route_race_gcc.py",
    "pure":PLAYERS/"grandmaster_v5_pure.py",
    "prompt":PLAYERS/"challenger_v6_prompt.py",
}
FROZEN_SHA={
    "balanced":"3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad",
    "v5-gen":"52267c58eb11b25c41d52358f38819d30818ab0be0f81cd722f4f7ec302a45df",
    "race-frozen":"2343fcf65695f2045a942a61caf3dbbf9d23106c8f192c2f35d8c1b73464bc9c",
}
CARDS={
    "dark-dev":("dark","dev",0,9),
    "reveal-dev":("reveal","dev",0,9),
    "dark-fresh-a":("dark","fresh",0,12),
    "dark-fresh-b":("dark","fresh",12,24),
    "reveal-fresh-a":("reveal","fresh",0,12),
    "reveal-fresh-b":("reveal","fresh",12,24),
}


def assets():
    found={name:fingerprint(path) for name,path in ROSTER.items()}
    if any(found[k]!=v for k,v in FROZEN_SHA.items()):
        raise ValueError("archival control changed")
    return dict(players=found,rules={k:fingerprint(v) for k,v in arena.PROFILES.items()},
                referee=fingerprint(ENGINE))


def register():
    arena.SCRIPTS.update(ROSTER)


def new_rows():
    known=[p for cohort in ("dev","new") for _,_,p in oracle_openings(cohort)]
    known.extend((WAVE5/"fresh").glob("??.txt"))
    if len(known)!=42:
        raise ValueError("expected only known development and Wave 4/5 generated tables")
    identities={family_identity(p) for p in known}
    FRESH.mkdir(parents=True,exist_ok=True)
    recorded=[]
    for n in range(24):
        seed=915601+n
        path=FRESH/f"{n:02d}.txt"
        data=subprocess.check_output([ENGINE,"generate",str(seed)],cwd=FRESH,timeout=5)
        if path.exists() and data!=path.read_bytes():
            raise ValueError("locked seeded native opening changed")
        if not path.exists():
            path.write_bytes(data)
        key=family_identity(path)
        if key in identities:
            raise ValueError("generated family repeats known research layout")
        identities.add(key)
        first=n%4
        extra=((0,1,3,2),(1,3,0,2))
        focus=(first+n//4)%4 if n<16 else extra[(n-16)//4][first]
        recorded.append(dict(table=n,group=n,seed=seed,first=first,
                             focal={p:(focus+i)%4 for i,p in enumerate(POOL)},sha256=fingerprint(path)))
    for p in POOL:
        seats=Counter(x["focal"][p] for x in recorded)
        relative=Counter((x["focal"][p]-x["first"])%4 for x in recorded)
        if seats!=relative or sorted(seats.values())!=[6]*4:
            raise ValueError("relative mover order is confounded with partner")
    if LOCK.exists() and read(LOCK)!=recorded:
        raise ValueError("would overwrite the published layout lock")
    if not LOCK.exists():
        write_receipt(LOCK,recorded)
    return recorded


def manifest(kind):
    if kind=="dev":
        return oracle_openings("dev")
    locked=read(LOCK)
    values=[(x["table"],x["group"],FRESH/f'{x["table"]:02d}.txt') for x in locked]
    if len(values)!=24 or [fingerprint(path) for _,_,path in values]!=[x["sha256"] for x in locked]:
        raise ValueError("fresh evaluation files differ from the pre-lock")
    return values


def mirror_legs(folder,path,profile,table,first,candidate,enemy):
    return [arena.match(ENGINE,folder,path,profile,first,1+table*4,
                        [candidate if s&1==team else enemy for s in range(4)])
            for team in (0,1)]


def single_pair(folder,path,profile,table,first,seat,partner):
    old=["balanced"]*4
    old[seat^2]=partner
    new=old.copy()
    new[seat]="pure"
    control=arena.match(ENGINE,folder,path,profile,first,1+table*4+seat,old)
    challenger=arena.match(ENGINE,folder,path,profile,first,1+table*4+seat,new)
    return dict(seat=seat,partner=partner,baseline=control,pure=challenger)


def play(folder,profile,source,entry):
    table,group,path=entry
    lock=None if source=="dev" else read(LOCK)[table]
    first=table%4 if lock is None else lock["first"]
    prompt={}
    if source=="dev" or table<12:
        prompt={name:mirror_legs(folder,path,profile,table,first,"prompt",name) for name in STANDALONE_RIVALS}
    rivals=("balanced","route") if source=="dev" else POOL
    pure={name:mirror_legs(folder,path,profile,table,first,"pure",name) for name in rivals}
    focals=([(s,POOL[(table+s)%3]) for s in range(4)] if source=="dev"
            else [(s,p) for p,s in lock["focal"].items()])
    solo=[single_pair(folder,path,profile,table,first,s,p) for s,p in focals]
    return dict(table=table,group=group,source=source,profile=profile,first=first,
                prompt=prompt,pure=pure,solo=solo)


def stage(card):
    register()
    if assets()!=read(GATE)["assets"]:
        raise ValueError("arena asset differs from the inspected executable")
    profile,source,lo,hi=CARDS[card]
    cohort=manifest(source)[lo:hi]
    folder=CASES/f"{profile}-{source}"
    folder.mkdir(parents=True,exist_ok=True)
    first=next((i for i,c in enumerate(cohort) if not (folder/f"{c[0]:02d}.json").exists()),None)
    if first is None or first%3:
        raise ValueError("completed or partial stage requires explicit review")
    for entry in cohort[first:first+3]:
        dest=folder/f"{entry[0]:02d}.json"
        if dest.exists():
            raise ValueError("would replace a frozen arena record")
        write_receipt(dest,play(folder,profile,source,entry))
    return len(cohort[first:first+3])


def summaries(profile,source):
    folder=CASES/f"{profile}-{source}"
    rows=[read(folder/f"{i:02d}.json") for i,_,_ in manifest(source)]
    expected=9 if source=="dev" else 24
    assert len(rows)==expected
    assert all(row["profile"]==profile and row["source"]==source for row in rows)
    output={}
    completion=Counter()
    faults=[]
    elapsed=0.
    for family in ("pure","prompt"):
        stat=defaultdict(list)
        for row in rows:
            group=row["group"]
            for name,legs in row[family].items():
                stat[name].append((group,legs))
                for leg in legs:
                    completion[leg["result"]["kind"]]+=1
                    elapsed+=leg["total_seconds"]
                    if leg["result"]["kind"]!="natural":
                        faults.append(dict(table=row["table"],family=family,role=name,game=leg["result"]))
        output[family]={role:mirror(v) for role,v in sorted(stat.items())}
    solos=defaultdict(list)
    for row in rows:
        for c in row["solo"]:
            team=c["seat"]%2
            solos[c["partner"]].append((row["group"],points(c["pure"],team),points(c["baseline"],team)))
            for k in ("pure","baseline"):
                match=c[k]
                completion[match["result"]["kind"]]+=1
                elapsed+=match["total_seconds"]
                if match["result"]["kind"]!="natural":
                    faults.append(dict(table=row["table"],family=k,role=c["partner"],game=match["result"]))
    output.update(solo={p:summary(v) for p,v in sorted(solos.items())},runs=dict(completion),
                  faults=faults,seconds=round(elapsed,3))
    return output


def finish():
    result={}
    all_games=Counter()
    for mode in ("dark","reveal"):
        for source in ("dev","fresh"):
            record=summaries(mode,source)
            result[f"{mode}/{source}"]=record
            all_games.update(record["runs"])
    if sum(all_games.values())!=1044:
        raise ValueError("incomplete Wave 6 preregistered matrix")
    out=dict(panels=result,total=dict(all_games),assets=assets(),gate=read(GATE))
    write_receipt(WORK/"evidence.json",out)
    return out

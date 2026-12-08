"""Native differential, proof fixtures, observer isolation and latency gates."""
from collections import Counter
import json
from random import Random
import subprocess
from time import perf_counter
from unittest.mock import patch

from arena_runner import seat_init_packets
from serial_worker import write_receipt
from wave4_arena_runtime import PROTO, SCRIPTS, fixture, match
from wave4_kernels_audit import (hidden_invariance, load, protocol_snippets, trusted_frames,
                                turns_for, whole_zero, zero_audit)
from wave4_tactics_audit import four_omissions
from wave6_schedule import ENGINE, GATE, ROSTER, WORK, assets, register
from wave5_tables import oracle_openings


def known_field(v6,geo,ranks):
    board=[-1]*129
    for token,node in enumerate(geo.slots):
        board[node]=token
    return v6.Field(board)


def native_parity(mod,path):
    outcomes=Counter()
    ranks=tuple(map(int,path.read_text(encoding="utf-8").split()))
    exact=[{r:1.0} for r in ranks]
    hard=[mod.BITS[r] for r in ranks]
    values=[mod.VALUE]*100
    frames=0
    for mode in ("dark","reveal"):
        init,rows=trusted_frames(ENGINE,path,mode,0)
        geo=mod.Geometry(init)
        projection=mod.Projection(geo,hard,exact)
        field=known_field(mod,geo,ranks)
        retired=shown=0
        for row in rows:
            ev=row["event"]
            t=row["turn"]
            ours=sorted((a,b) for a in field.places[t["actor"]]
                        for b in geo.piece(a,t["actor"],ranks[field.occ[a]],field.occ))
            if ours!=sorted(map(tuple,t["legal"])):
                raise ValueError(f"native legal set mismatch at {t['ply']}")
            b,=projection.steps(field,{},ev[2:4],retired,ev[1],t["quiet"],t["ply"],shown,values)
            retired|=ev[6]
            shown|=ev[5]
            pieces=[ranks[x] if x>=0 else -1 for x in b.field.occ]
            if (b.weight,b.retired,b.revealed,b.terminal,b.quiet,pieces)!=(
                    1.,retired,shown,row["result"],row["quiet"],row["ranks"]):
                raise ValueError(f"analytic known-rank transition differs at {t['ply']}")
            if not b.terminal and b.actor!=row["next"]:
                raise ValueError("analytic rotation disagrees with native rules")
            outcomes[ev[4]]+=1
            frames+=1
            field=b.field
    if set(outcomes)!={0,1,2,3}:
        raise ValueError("native audit did not exercise all collision results")
    return dict(frames=frames,outcomes=dict(outcomes))


def exact_support(mod):
    prng=Random(915711)
    edges=0
    for _ in range(26):
        ranks=list(mod.RANK_SLOTS)
        prng.shuffle(ranks)
        raw=[mod.BITS[r]|sum(mod.BITS[q] for q in range(12) if q!=r and prng.random()<.22) for r in ranks]
        keep=mod.gcc(raw)
        if keep is None:
            raise ValueError("constructively feasible assignment was rejected")
        for i,mask in enumerate(raw):
            for rank in mod.MASK_RANKS[mask]:
                only=raw.copy()
                only[i]=mod.BITS[rank]
                assert bool(keep[i]&mod.BITS[rank])==(mod.assignment(tuple(only)) is not None)
                edges+=1
    return edges


def native_endings(mod,path):
    statuses=[]
    for profile in ("dark","reveal"):
        stream=subprocess.check_output(fixture(ENGINE,"edges",profile,path,0,1),timeout=10)
        init,*frames=map(json.loads,stream.splitlines())
        geo=mod.Geometry(init)
        for i,row in enumerate(frames):
            event=row["event"]
            ranks=[0]*100
            occ=[-1]*129
            def place(n,t,r):
                occ[n],ranks[t]=t,r
            place(28 if i==2 else 26,0,mod.FLAG)
            place(56,25,mod.FLAG)
            place(event[2],1,mod.BOMB if i<2 else mod.CO)
            if i:
                place(4 if i==1 else 50,26,mod.BOMB if i==1 else mod.MAR)
            engine=mod.Projection(geo,[mod.BITS[r] for r in ranks],[{r:1.} for r in ranks])
            turn=row["turn"]
            b,=engine.steps(mod.Field(occ),{},event[2:4],12,0,turn["quiet"],turn["ply"],0,[mod.VALUE]*100)
            assert (b.retired,b.revealed,b.quiet,b.terminal)==(12|event[6],event[5],row["quiet"],row["result"])
            statuses.append(dict(profile=profile,case=i,terminal=b.terminal))
    assert {x['terminal'] for x in statuses}=={1,2,3,4}
    return statuses


def mixed_fixtures(mod,init,path):
    geo=mod.Geometry(init)
    ranks=list(map(int,path.read_text(encoding="utf-8").split()))
    mine,small=ranks[:25].index(mod.MINE),ranks[:25].index(mod.PLAT)
    hard=[mod.BITS[r] for r in ranks]
    exact=[{r:1.0} for r in ranks]
    for t in (mine,small):
        hard[t]=mod.BITS[mod.MINE]|mod.BITS[mod.PLAT]
        exact[t]={mod.MINE:.5,mod.PLAT:.5}
    proj=mod.Projection(geo,hard,exact)
    occ=[-1]*129
    occ[0]=small
    f=mod.Field(occ)
    assert proj.active(0,f,{})[:2]==(mod.MAYBE_SKIP,.5)
    assert proj.active(0,f,{mine:{mod.MINE:1.}})[0]==mod.CERTAIN_ACT
    assert proj.active(0,f,{small:{mod.MINE:1.}})[0]==mod.CERTAIN_SKIP
    occ[1]=25
    f=mod.Field(occ)
    patch={small:{mod.DIV:1.},25:{mod.ENG:.25,mod.CORPS:.20,mod.DIV:.40,mod.BOMB:.15}}
    weights={col:w for w,col,*_ in proj.battle(f,patch,(0,1),0,[mod.VALUE]*100,False)}
    assert set(weights)=={1,2,3} and all(abs(weights[k]-v)<1e-8 for k,v in ((1,.25),(2,.2),(3,.55)))
    empty=mod.Field([-1]*129)
    wall=empty.occ.copy()
    wall[21]=25
    cleared=geo.live_hops(empty,[20],0,False)[22]
    obstructed=geo.live_hops(mod.Field(wall),[20],0,False)[22]
    assert cleared==1 and obstructed>cleared
    eng=geo.live_hops(empty,[21],1,True)[15]
    ord_=geo.live_hops(empty,[21],1,False)[15]
    assert eng==1 and ord_>=2
    return dict(three_states=True,full_collision_mass=weights,ordinary_blocker=True,engineer_turn=True)


def slot_fixture(pure,mod,packet):
    board=pure.GrandmasterV5(packet)
    scored=[(20.-i,(i,i+1),6.-i/10 if i>=8 else 0.,(),[]) for i in range(16)]
    gains={x[1]:x[2] for x in scored}
    selected=pure.GrandmasterV5.pure_nominate(board,
        [(row[0],row[1],[],4) for row in scored],gains,True,{},12)
    assert {scored[i][1] for i in (8,9,10)}<={x[1] for x in selected}
    independent=mod.Challenger.nominate(scored,.25,12)
    assert {scored[i][1] for i in (8,9,10)}<={x[1] for x in independent}
    board.board=[-1]*129
    board.board[26]=26
    board.board[22]=64+30
    guard=board.board[22]
    board.belief={guard:((pure.ENGINEER,1.),)}
    assert board.corridor_threat(board.board,3,[(26,0,1.)],0)>0
    x=board.later_reply_pressure(board.board,1,[(26,0,1.)],0)
    assert x>0 and board.later_reply_pressure(board.board,1,[(26,0,1.)],1<<3)==0.
    board.v5_recent[2].append((65,33,1))
    assert board.intent_bonus(1,32)==0.
    board.v5_recent[2].append((65,33,1))
    assert board.intent_bonus(1,32)==0.
    board.v5_recent[2].append((33,36,1))
    assert board.intent_bonus(1,32)==.45
    return dict(defense_slots=3,second_enemy_pressure=x,single_ally_probe=0.,sustained=.45)


def proxy_swaps(prompt,pure,openings):
    checks=Counter()
    for i,path in enumerate(openings):
        for s in range(4):
            init,rows=trusted_frames(ENGINE,path,"dark" if i%2==0 else "reveal",s)
            packet=seat_init_packets(init,PROTO,1000)[s]
            original=dict(rows[0]["turn"],type="turn")
            altered=dict(original,ranks=original["ranks"].copy())
            a,b=s*30+26,s*30+28
            altered["ranks"][a],altered["ranks"][b]=altered["ranks"][b],altered["ranks"][a]
            if original["ranks"]==altered["ranks"]:
                raise ValueError("vacuous private-rank swap")
            x,y=(prompt.Challenger(packet) for _ in range(2))
            x.prepare(original)
            y.prepare(altered)
            assert x.public_belief==y.public_belief and x.public_proxy(x.field,s^2,x.public_belief)==y.public_proxy(y.field,s^2,y.public_belief)
            checks["prompt"]+=1
            x,y=(pure.GrandmasterV5(packet) for _ in range(2))
            for p,t in ((x,original),(y,altered)):
                p._sync_turn(t)
                p._build_beliefs_and_summary(t)
            assert x.pub_belief==y.pub_belief and x._pick_public_ally_move(x.board,s^2)==y._pick_public_ally_move(y.board,s^2)
            checks["pure"]+=1
    return dict(checks)


def timings(mode,path,factories):
    init,rows=trusted_frames(ENGINE,path,mode,0)
    players={}
    times={name:[] for name in factories}
    for seat,p,t in turns_for(init,rows,mode):
        for name,make in factories.items():
            if (name,seat) not in players:
                players[name,seat]=make(p)
            start=perf_counter()
            move=players[name,seat].choose(t)
            times[name].append(1000.0*(perf_counter()-start))
            if move not in t["legal"]:
                raise ValueError("audit selected a move outside the native legal list")
    total={}
    for name,ms in times.items():
        counts=Counter()
        max_gap=0.
        for seat in range(4):
            p=players.get((name,seat))
            if p is None:
                continue
            t=getattr(p,"telemetry",getattr(p,"diagnostics",{}))
            max_gap=max(t.get("max_stock_residual",0.),max_gap)
            counts.update({k:v for k,v in t.items() if k!="max_stock_residual"})
            if name=="route":
                counts["inventory_pruned"]+=p.inventory_pruned
                assert len(p.tokens)==4 and all(len(row)==25 for row in p.tokens)
        ms.sort()
        total[name]=dict(roots=len(ms),p50_ms=ms[len(ms)//2],p99_ms=ms[(99*len(ms)-1)//100],
                         max_ms=max(ms),counters=dict(counts),stock_residual=max_gap)
    return total


def audit():
    start=perf_counter()
    folder=WORK/"gate"
    folder.mkdir(parents=True,exist_ok=True)
    dev=[p for _,_,p in oracle_openings("dev")]
    earlier=[p for _,_,p in oracle_openings("new")]
    prompt,pure,racer,fort=(load(ROSTER[n]) for n in ("prompt","pure","route","fortress"))
    init,_=trusted_frames(ENGINE,dev[0],"dark",0)
    pkt=seat_init_packets(init,PROTO,1000)[0]
    source=ROSTER["prompt"].read_text(encoding="utf-8")
    if any(k in source for k in ("grandmaster_v3","from random","def worlds(","import random")):
        raise ValueError("standalone implementation is not independent or contains a world sampler")
    with patch.dict(SCRIPTS,{"graft":ROSTER["pure"],"independent":ROSTER["prompt"]}):
        hidden=hidden_invariance(ENGINE,folder,earlier)
        zero=whole_zero(ENGINE,folder,dev[0])
        snapshots=zero_audit(ENGINE,folder,dev[0])
        protocol=protocol_snippets(ENGINE,folder,dev[0])
        omissions=four_omissions(pkt)
    parity=native_parity(prompt,dev[0])
    parity["ends"]=native_endings(prompt,dev[0])
    fixtures=mixed_fixtures(prompt,pkt,dev[0])|slot_fixture(pure,prompt,pkt)
    capacity=exact_support(prompt)
    proxies=proxy_swaps(prompt,pure,earlier[:4])
    configs={"prompt":prompt.Challenger,"pure":pure.GrandmasterV5,"route":racer.InventoryRace,
             "fortress":lambda p:fort.GrandmasterV3(p,{"full_cycle_threat":True,"dynamic_defense":True,"ally_blend":.15})}
    clocks={mode:timings(mode,dev[i],configs) for i,mode in enumerate(("dark","reveal"))}
    register()
    smokes=[match(ENGINE,folder,dev[i],mode,i,i+1,roster) for i,(mode,roster) in enumerate((
              ("dark",["prompt","balanced","route","fortress"]),
              ("reveal",["pure","fortress","balanced","route"])))]
    report=dict(assets=assets(),hidden=hidden,proxies=proxies,zero=zero,snapshots=snapshots,protocol=protocol,
                omissions=omissions,parity=parity,fixtures=fixtures,capacity_edges=capacity,
                clocks=clocks,smoke=smokes,seconds=round(perf_counter()-start,3))
    write_receipt(GATE,report)
    for clock in clocks.values():
        for name,limit in (("prompt",45.),("pure",40.)):
            item=clock[name]
            if item["p99_ms"]>limit or item["counters"].get("clock_fallback") or item["counters"].get("fallback_input") or item["stock_residual"]>1e-6:
                raise ValueError("timing, input synchronization, or capacity gate did not pass")
    if set(hidden.values())!={16} or set(proxies.values())!={16} or any(m["result"]["kind"]=="technical" for m in smokes):
        raise ValueError("isolation or protocol gate did not pass")
    return report

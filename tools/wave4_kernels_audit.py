"""Exercise public inputs, native parity, and frozen-copy equivalence."""
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from random import Random
import subprocess
import sys
from time import perf_counter

from arena_runner import Peer, check_reply, seat_init_packets
from wave4_arena_runtime import PROTO, SCRIPTS, fixture

FEATURES = ("use_omission_ledger","use_persona_ally","use_combined_arms","use_observer_stealth")
OFF = dict.fromkeys(FEATURES,False)


def load(path):
    spec=spec_from_file_location(path.stem,path)
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def trusted_frames(engine,path,profile,first):
    run=subprocess.run(fixture(engine,'parity',profile,path,first,1),check=True,
                       timeout=12,capture_output=True)
    rows=list(map(json.loads,run.stdout.splitlines()))
    return rows[0],rows[1:]


def turns_for(init, rows,profile, actor=None):
    packets=seat_init_packets(init,PROTO,1000)
    prefix=[]
    cursors=[0]*4
    for part in rows:
        turn=part['turn']
        s=turn['actor']
        if actor is None or actor == s:
            yield s,packets[s],dict(turn,type='turn',events=prefix[cursors[s]:])
            cursors[s]=len(prefix)
        prefix.append(part['event'])


def parity(engine,opening):
    kernel=load(SCRIPTS['independent'])
    ranks=tuple(map(int,opening.read_text().split()))
    outcomes=Counter()
    terminal=Counter()
    calls=0
    for mode in ('dark','reveal'):
        init,rows=trusted_frames(engine,opening,mode,0)
        board=kernel.Board(init)
        assert board.ok and len(board.slots)==100
        occ=[-1]*129
        for token,node in enumerate(board.slots):
            occ[node]=token
        world=(occ,ranks,init['first_actor'],0,0,0,0,0)
        for row in rows:
            turn=row['turn']
            ev=row['event']
            actor=turn['actor']
            legal={tuple(v) for v in turn['legal']}
            baseline=set(board.moves(actor,world))
            if baseline!=legal or world[2]!=actor:
                raise ValueError(f"legal parity failure {mode} ply {world[5]}")
            old=world
            world=board.step(world,tuple(ev[2:4]))
            post,_,nxt,dead,revealed,_,quiet,result=world
            expected=(old[3]|ev[6],old[4]|ev[5],row['quiet'],row['result'],row['ranks'])
            actual=(dead,revealed,quiet,result,[ranks[t] if t>=0 else -1 for t in post])
            if expected!=actual or result==0 and nxt!=row['next']:
                raise ValueError(f"step parity failure {mode} ply {world[5]}")
            outcomes[ev[4]]+=1
            terminal[result]+=1
            calls+=1
    assert calls and set(outcomes)=={0,1,2,3}
    return dict(steps=calls,outcomes=outcomes,terminal=terminal)


def gcc_selftest():
    m=load(SCRIPTS['independent'])
    rng=Random(913455)
    checked=0
    for _ in range(32):
        assignment=list(m.RANK_SLOTS)
        rng.shuffle(assignment)
        masks=[m.BITS[a]|sum(m.BITS[r] for r in range(12) if rng.random()<.21 and r!=a) for a in assignment]
        pruned=m.gcc(masks)
        for token,mask in enumerate(masks):
            for rank in m.MASK_RANKS[mask]:
                pinned=masks.copy()
                pinned[token]=m.BITS[rank]
                if bool(pruned[token]&m.BITS[rank]) != bool(m.matching(pinned) is not None):
                    raise ValueError('GCC residual arc disagrees with forced matching')
                checked+=1
    return checked


def zero_audit(engine,folder,opening):
    v3=load(SCRIPTS['v3'])
    v5=load(SCRIPTS['graft'])
    profiles=[]
    for mode in ('dark','reveal'):
        init,rows=trusted_frames(engine,opening,mode,0)
        counts,changed,records=Counter(),Counter(),{}
        for seat,packet,turn in turns_for(init,rows,mode):
            if seat not in records:
                records[seat]=(v3.GrandmasterV3(packet),v5.GrandmasterV5(packet,OFF),
                               v5.GrandmasterV5(packet))
            base,off,on=records[seat]
            a=base.choose(turn,use_clock=False)
            b=off.choose(turn,use_clock=False)
            c=on.choose(turn,use_clock=False)
            if a!=b or a not in turn['legal'] or c not in turn['legal']:
                raise ValueError(f'frozen zero audit mismatch at {mode} ply {turn["ply"]}')
            counts[seat]+=1
            changed[seat]+=a!=c
        profiles.append(dict(profile=mode, compared=sum(counts.values()),changed_full=sum(changed.values()),
                             by_seat=dict(counts), native_terminated=rows[-1]['result']!=0))
    return profiles


def protocol_snippets(engine,folder,opening):
    base,rows=trusted_frames(engine,opening,'reveal',0)
    raw=list(turns_for(base,rows,'reveal',0))
    initial,turn=raw[0][1:]
    next_turn=raw[1][2]
    total=0
    for name in ('graft','independent'):
        module=load(SCRIPTS[name])
        no_moves=dict(type='match_end',version=1,episode=1,seat=0,ply=0,kind='technical',winner=1,
                      reason='protocol-audit',events=[])
        output=StringIO()
        module.run(StringIO(''.join(json.dumps(p)+'\n' for p in (initial,no_moves))),output)
        if output.getvalue():
            raise ValueError('unexpected stdout after a zero-action match')
        for version in (1,2):
            opened=dict(initial,version=version)
            script=[sys.executable,'-I','-B',SCRIPTS[name]]
            if version==2:
                geo=load(SCRIPTS['independent']).Board(base)
                values=list(map(int,opening.read_text().split()))
                opened['own_opening']=[[node,values[t]] for t,node in enumerate(geo.slots) if node//30==0]
            player=Peer(script,folder)
            try:
                player.exchange(opened,reply=False)
                for t in (turn,next_turn):
                    local=dict(t,version=version)
                    check_reply(player.exchange(local,timeout=1),local)
                    total+=1
                player.exchange(dict(no_moves,version=version,ply=next_turn['ply']),reply=False)
                if player.process.wait(timeout=2)!=0:
                    raise ValueError('protocol child close failed')
            finally:
                player.close()
    return total


def swap_own(opening,kind):
    vals=list(map(int,opening.read_text().split()))
    geo_slots=[k for k in range(30) if kind[k]!=1]
    flags=[geo_slots.index(h) for h in (26,28)]
    vals[flags[0]],vals[flags[1]]=vals[flags[1]],vals[flags[0]]
    return vals


def public_invariance(engine,opening):
    graft=load(SCRIPTS['graft'])
    m=load(SCRIPTS['independent'])
    init,rows=trusted_frames(engine,opening,'dark',0)
    tests=0
    for seat,packet,turn in turns_for(init,rows,'dark',0):
        if any(e[4] for e in turn['events']) or tests>=16:
            break
        a,b=m.Challenger(packet),m.Challenger(packet)
        ga,gb=graft.GrandmasterV5(packet),graft.GrandmasterV5(packet)
        bm=a.map.kind
        alternate=swap_own(opening,bm)
        t2=dict(turn,ranks=turn['ranks'].copy())
        slots=[n for n in range(30) if bm[n]!=1]
        for n in slots:
            if turn['ply']==0:
                t2['ranks'][n]=alternate[slots.index(n)]
        if turn['ply']>0:
            for h1,h2 in ((26,28),):
                t2['ranks'][h1],t2['ranks'][h2]=t2['ranks'][h2],t2['ranks'][h1]
        # Every probe creates its own complete prefix, so it also tests late initialisation.
        upto=[row['event'] for row in rows[:turn['ply']]]
        t1=dict(turn,events=upto)
        t2=dict(t2,events=upto)
        a.hist.sync(t1); b.hist.sync(t2)
        _,ap=a.hist.views()
        _,bp=b.hist.views()
        assert ap==bp and a.public_proxy(a.hist.board,2,ap)==b.public_proxy(b.hist.board,2,bp)
        ga._sync_turn(t1); gb._sync_turn(t2)
        ga._build_beliefs_and_summary(t1); gb._build_beliefs_and_summary(t2)
        assert ga.pub_belief==gb.pub_belief and ga._pick_public_ally_move(ga.board,2)==gb._pick_public_ally_move(gb.board,2)
        tests+=1
    return tests


def live_frames(engine,opening):
    scripts={name:load(SCRIPTS[name]) for name in ('independent','graft')}
    evidence={}
    for mode in ('dark','reveal'):
        init,rows=trusted_frames(engine,opening,mode,0)
        players={}
        times={name:[] for name in scripts}
        for s,packet,turn in turns_for(init,rows,mode):
            for name,module in scripts.items():
                cls=module.Challenger if name=='independent' else module.GrandmasterV5
                if (name,s) not in players:
                    players[name,s]=cls(packet)
                started=perf_counter()
                move=players[name,s].choose(turn)
                times[name].append(round((perf_counter()-started)*1000,4))
                if move not in turn['legal']:
                    raise ValueError('audit got an illegal prediction')
        for name,ms in times.items():
            counts=Counter()
            for s in range(4):
                if (name,s) in players:
                    p=players[name,s]
                    counts.update(p.telemetry if name=='independent' else p.diagnostics)
            ms.sort()
            evidence[f'{mode}-{name}']=dict(turns=len(ms),counts=dict(counts),
                p50_ms=ms[len(ms)//2],p99_ms=ms[(99*len(ms)-1)//100],max_ms=max(ms))
    return evidence



def edge_parity(engine,opening):
    m=load(SCRIPTS["independent"])
    answers=[]
    for profile in ('dark','reveal'):
        run=subprocess.run(fixture(engine,'edges',profile,opening,0,1),check=True,timeout=10,capture_output=True)
        init,*frames=map(json.loads,run.stdout.splitlines())
        geo=m.Board(init)
        for i,row in enumerate(frames):
            event=row['event']
            r=[0]*100
            occ=[-1]*129
            def place(n,t,v):
                occ[n]=t
                r[t]=v
            place(28 if i==2 else 26,0,m.FLAG)
            place(56,25,m.FLAG)
            place(event[2],1,m.BOMB if i<2 else m.CO)
            if i>0:
                place(4 if i==1 else 50,26,m.BOMB if i==1 else m.MAR)
            turn=row['turn']
            changed=geo.step((occ,r,0,12,0,turn['ply'],turn['quiet'],0),tuple(event[2:4]))
            if (changed[3],changed[4],changed[6],changed[7])!=(12|event[6],event[5],row['quiet'],row['result']):
                raise ValueError(f"end-case parity disagreement: {profile} fixture {i}")
            answers.append(dict(profile=profile,case=i,result=row['result'],collision=event[4],
                                reveal=event[5],retired=event[6]))
    return answers


def hidden_invariance(engine,folder,openings):
    drafts={name:load(SCRIPTS[name]) for name in ('independent','graft')}
    counts=Counter()
    for profile in ('dark','reveal'):
        for focal,path in enumerate(openings[:4]):
            reference=trusted_frames(engine,path,profile,focal)[0]
            m=drafts['independent']
            geo=m.Board(reference)
            baseline=list(map(int,path.read_text().split()))
            for target in (focal^1,focal^2):
                alternate=baseline.copy()
                start=target*25
                options=[t for t in range(start,start+25) if geo.slots[t]%30//5==0]
                pair=next((a,b) for a in options for b in options if baseline[a]!=baseline[b])
                alternate[pair[0]],alternate[pair[1]]=alternate[pair[1]],alternate[pair[0]]
                swap=folder/'isolation-swap.txt'
                swap.write_text(' '.join(map(str,alternate))+'\n')
                x,xrows=trusted_frames(engine,path,profile,focal)
                y,yrows=trusted_frames(engine,swap,profile,focal)
                if x==y and xrows[0]['turn']==yrows[0]['turn'] and xrows[0]['ranks']!=yrows[0]['ranks']:
                    ip=seat_init_packets(x,PROTO,1000)[focal]
                    for name,mod in drafts.items():
                        C=mod.Challenger if name=='independent' else mod.GrandmasterV5
                        a,b=C(ip),C(dict(ip,episode=2))
                        left=dict(xrows[0]['turn'],type='turn')
                        right=dict(yrows[0]['turn'],type='turn',episode=2,legal=list(reversed(left['legal'])))
                        if a.choose(left,use_clock=False)!=b.choose(right,use_clock=False):
                            raise ValueError(f'{name} leaks hidden position or legal list order')
                        counts[name]+=1
                else:
                    raise ValueError('same-observation swap was vacuous')
    return dict(counts)



def whole_zero(engine,folder,opening):
    v3=load(SCRIPTS['v3'])
    v5=load(SCRIPTS['graft'])
    evidence=[]
    for k,profile in enumerate(('dark','reveal')):
        ref=Peer(fixture(engine,'match',profile,opening,k,1),folder)
        try:
            init=ref.exchange()
            packets=seat_init_packets(init,PROTO,1000)
            originals=[v3.GrandmasterV3(p) for p in packets]
            disabled=[v5.GrandmasterV5(p,OFF) for p in packets]
            cursors=[0]*4
            events=[]
            final=None
            while not final:
                card=ref.exchange()
                seat=card['actor']
                turn=dict(card,type='turn',events=events[cursors[seat]:])
                a=originals[seat].choose(turn,use_clock=False)
                b=disabled[seat].choose(turn,use_clock=False)
                if a!=b or a not in turn['legal']:
                    raise ValueError(f'all-off full game diverged at ply {card["ply"]}')
                cursors[seat]=len(events)
                post=ref.exchange(dict(episode=1,ply=len(events),move=a))
                events.append(post['event'])
                final=post['result']
            if ref.process.wait(timeout=3)!=0:
                raise ValueError('zero equivalence referee failed to terminate')
            evidence.append(dict(profile=profile,plies=len(events),result=final,compared=len(events)))
        finally:
            ref.close()
    return evidence

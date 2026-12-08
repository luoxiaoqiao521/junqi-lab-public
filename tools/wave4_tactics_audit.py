"""Deterministic positive and negative checks for the v5 tactical operators."""
from wave4_kernels_audit import load
from wave4_arena_runtime import SCRIPTS


def subjects(init):
    g=load(SCRIPTS['graft'])
    m=load(SCRIPTS['independent'])
    return ((m.Challenger(init),m),(g.GrandmasterV5(init),g))


def counter(player,name):
    if hasattr(player,'hist'):
        return player.hist.ledger.hits[name]
    return player.diagnostics[name]


def feed(p,event):
    if hasattr(p,'hist'):
        return p.hist.ledger.update(p.hist,event)
    return p.observe_omissions(event)


def reset(p,m,placements):
    h=p.hist if hasattr(p,'hist') else p
    h.board[:]=[-1]*129
    masks=h.dom if hasattr(p,'hist') else h.pub_dom
    for node,origin,mask in placements:
        token=h.slots.index(origin) if hasattr(p,'hist') else origin
        h.board[node]=token
        masks[token]=mask
    return h


def four_omissions(init):
    results=[]
    for p,m in subjects(init):
        b=tuple(1<<r for r in range(12))
        low=m.PLAT if hasattr(p,'hist') else m.PLATOON
        high=m.MAR if hasattr(p,'hist') else m.MARSHAL
        # Enemy at the mouth, quiet block available. Removing the blocking mover
        # or making the outward move itself a defense must suppress the inference.
        placements=[(56,56,b[0]|b[1]),(51,1,b[low]),(50,50,b[low]),(32,32,b[low])]
        h=reset(p,m,placements)
        feed(p,[20,1,32,33,0,0,0,0])
        assert counter(p,'hq-rescue')==1
        h=reset(p,m,[v for v in placements if v[0]!=50])
        feed(p,[38,1,32,33,0,0,0,0])
        assert counter(p,'hq-rescue')==1
        # Attacker ignored a bounded defender. A possible bomb is a negative control.
        reset(p,m,[(32,32,b[low]|b[high]),(33,1,b[low]|b[2])])
        feed(p,[39,1,32,31,0,0,0,0])
        assert counter(p,'safe-capture')==0
        reset(p,m,[(32,32,b[low]|b[high]),(33,1,b[low])])
        feed(p,[40,1,32,31,0,0,0,0])
        assert counter(p,'safe-capture')==1
        # The same token advances along a genuine stretched track into a flag mouth.
        h=reset(p,m,[(24,32,b[low]|b[high]),(26,26,b[0]|b[1])])
        feed(p,[44,1,24,21,0,0,0,0])
        assert counter(p,'staging')==1
        feed(p,[45,1,24,21,0,0,0,0])
        assert counter(p,'staging')==1
        # Untouched row-2 piece had three separate opportunities.
        h=reset(p,m,[(30,30,b[low]),(35,35,b[2]|b[high]|b[3])])
        front=[token for token,node in enumerate(h.slots) if 30<=node<=39] if hasattr(
            p,'hist') else [node for node in h.seat_tokens[1] if node<=39]
        for t in front:
            h.moved[t]=True
        h.moved[h.board[35]]=False
        for ply in (48,52):
            feed(p,[ply,1,30,31,0,0,0,0])
        assert counter(p,'frozen-island')==0
        feed(p,[56,1,30,31,0,0,0,0])
        assert counter(p,'frozen-island')==1
        results.append(type(p).__name__)
    return results



def ablation_frames(engine,path):
    from collections import Counter
    from wave4_kernels_audit import FEATURES, trusted_frames, turns_for
    modules={name:load(SCRIPTS[name]) for name in ('graft','independent')}
    scores={}
    for profile in ('dark','reveal'):
        init,entries=trusted_frames(engine,path,profile,0)
        for name,m in modules.items():
            if name=='graft':
                factory=m.GrandmasterV5
            else:
                factory=m.Challenger
            players={}
            counters=Counter()
            for seat,packet,turn in turns_for(init,entries,profile):
                if seat not in players:
                    players[seat]=[factory(packet)]+[factory(packet,{feature:False}) for feature in FEATURES]
                bundle=players[seat]
                ref=[p.choose(turn,use_clock=False) for p in bundle]
                if any(move not in turn['legal'] for move in ref):
                    raise ValueError('ablation returned an illegal action')
                counters['common_roots']+=1
                for key,picked in zip(FEATURES,ref[1:],strict=True):
                    counters[key]+=picked!=ref[0]
            scores[profile+'/'+name]=dict(counters)
    return scores

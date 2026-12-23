"""The matching player of the duel: change only what is hidden, keep everything it has seen: are the boards it draws the same? Real network, real library, memory from move to move."""
import sys, json, numpy as np; sys.path[:0]=['tests/p3b','tools']
import duel as D, library_match as LM, human_moves as HM
from junqi import judge; from junqi.search import information_state, sample_worlds
net=HM.load(D.NET,'cuda'); lib=D.read('human-train'); r=np.random.default_rng(1); same=n=0; diff=[]; right=[]
G=LM.pickle_games()
for gi in (11,40,77,150,300):
    h=G[gi]; g=judge.game_from_layouts(h['layouts'],first=h['first'],allow_pass=True,direction=1); a=LM.LibraryMatch(net,lib,known=True)
    for t,x in enumerate(h['actions'][:170]):
        if int(g.turn)==gi%4 and t>=30:
            s=information_state(g,256); out=a(s,8,np.random.default_rng(t))
            if t%40<4:
                o=sample_worlds(s,1,r).games[0]; b=LM.LibraryMatch(net,lib,known=True); c=LM.LibraryMatch(net,lib,known=True); s2=information_state(o,256)
                p,q=([judge.record(z)['layouts'].tobytes() for z in m(st,8,np.random.default_rng(5)).games] for m,st in ((b,s),(c,s2)))
                same+=p==q; n+=1; diff.append((np.asarray(judge.record(o)['layouts'])!=np.asarray(h['layouts'])).sum())
                foe=[(s.seat+1)%4,(s.seat+3)%4]; right.append((t,np.mean([np.asarray(judge.record(z)['layouts'])[foe]==np.asarray(h['layouts'])[foe] for z in out.games])))
        g.step(int(x))
print('same boards in',same,'of',n,'positions; hidden pieces that differed: ',min(diff),'to',max(diff)); print('enemy pieces right on its boards (dead ones included):',[(t,round(float(v),2)) for t,v in right])

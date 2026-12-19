"""OC1 selection check on logged root shortlists: true minus believed danger of hidden-target big-piece attack candidates,
chosen vs shortlisted-but-not-chosen vs not shortlisted, reweighted to the chosen rows' (attacker, raw danger decile)
cells; game-clustered bootstrap SE of the shortlisted/chosen ratio. Aggregates only.

  shortlist_gap.py <cands_search.f64>     (tests/fw1/arena.cpp cands stage with search=1)
"""
import sys

import numpy as np

R=np.fromfile(sys.argv[1]).reshape(-1,33)
g=R[:,0].astype(int); att=R[:,7].astype(int); d=R[:,8].astype(int); P=R[:,21:]
c=np.select([d==2,d==1,d>=att],[0,1,2],3)
dr=P[:,2]+P[:,1]+np.array([P[i,a:].sum() for i,a in enumerate(att)])
dbk=np.minimum((dr*10).astype(int),9)
srch=R[:,14]==1; ch=R[:,6]==1; inl=R[:,15]==1; ex=R[:,5]==1
base=srch&ch&~ex; sl=srch&~ch&inl; ul=srch&~ch&~inl
y=(c<3).astype(float)
def gap(w, sm, msk):
    num=0.;wt=0.
    for a in (9,10,11):
        for b in range(10):
            s1=base&msk&(att==a)&(dbk==b); s2=sm&msk&(att==a)&(dbk==b)
            n1=(w*s1).sum(); n2=(w*s2).sum()
            if n1>0 and n2>0:
                num+=n1*((w*s2*(y-dr)).sum()/n2); wt+=n1
    return num/wt
ug=np.unique(g); rng=np.random.default_rng(1)
for nm,msk in (("lib",g%2==0),("cho",g%2==1),("all",np.ones(len(g),bool))):
    pt=[gap(np.ones(len(g)),s,msk) for s in (base,sl,ul)]
    bs=[]
    for _ in range(200):
        cnt=np.bincount(rng.integers(0,len(ug),len(ug)),minlength=len(ug))
        w=cnt[np.searchsorted(ug,g)].astype(float)
        a,b=gap(w,base,msk),gap(w,sl,msk); bs.append(b/a)
    print(nm,"chosen %.4f shortlisted %.4f unlisted %.4f ratio %.3f se %.3f"%(pt[0],pt[1],pt[2],pt[1]/pt[0],np.std(bs)), int((base&msk).sum()), int((sl&msk).sum()))

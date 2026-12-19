"""Frozen D10 endpoint. Oracle move changes join only here, after both predictions."""
import json
import math
from pathlib import Path
import sys
import numpy as np

SEED=93480121


def load(path):
    return [json.loads(x) for x in Path(path).read_bytes().splitlines()]


def effect(n,base,net):
    if not n.sum():
        return dict(rows=0)
    return dict(rows=int(n.sum()),baseline=float(base.sum()/n.sum()),candidate=float(net.sum()/n.sum()),
                rel=float(net.sum()/base.sum()-1.) if base.sum()>0 else None)


def estimate(group,n,b,a,draws):
    # Ratio of total losses, resampling entire games with both paired predictions.
    _,idx=np.unique(group,return_inverse=True)
    x,y=np.bincount(idx,b),np.bincount(idx,a)
    assert len(x)>1 and x.sum()>0 and len(x)==len(y)
    r=y.sum()/x.sum()
    sd=float(np.std((y-r*x)/x.mean(),ddof=1))
    rng=np.random.default_rng(SEED)
    estimates=[]
    for i in range(0,draws,500):
        boot=rng.integers(len(x),size=(min(draws-i,500),len(x)),dtype=np.int32)
        num,den=y[boot].sum(1),x[boot].sum(1)
        assert (den>0).all()
        estimates.append(num/den-1.)
    ci=np.quantile(np.concatenate(estimates),[.025,.975])
    return dict(**effect(n,b,a),games=len(x),sd_rel=sd,se_rel=sd/math.sqrt(len(x)),ci_rel=ci.tolist(),
                need_half_percent=math.ceil((2*sd/.005)**2),need_one_percent=math.ceil((2*sd/.01)**2))


def score(rows,oracle,draws=50000):
    assert len(rows)==len(oracle)==500
    keys=[(x['index'],x['ply'],x['mover']) for x in rows]
    assert keys==[(x['index'],x['ply'],x['mover']) for x in oracle]
    assert len(set(k[:2] for k in keys))==500 and {k[0] for k in keys}==set(range(2000,2400))
    assert all(x['dir']=='h4' and x['changed'] in (0,1) for x in oracle)
    flips=np.array([x['changed'] for x in oracle],bool)
    assert flips.sum()==328
    groups=np.array([k[0] for k in keys])
    n,b,a,wb,wa=[np.array([x[key] for x in rows],float) for key in ('n','base','net','wrong_base','wrong_new')]
    assert all(z.shape==(500,3) and np.isfinite(z).all() and (z>=0).all() for z in (n,b,a,wb,wa))
    assert (n<=25).all() and (n==np.floor(n)).all() and (wa<=n).all() and (wb<=n).all()
    assert ((b+a)[n==0]==0).all()
    assert (np.maximum(a,b)<=n*(-np.log(1e-9)+1e-6)).all()
    drift=np.array([x['column_drift'] for x in rows])
    assert np.isfinite(drift).all() and (drift>=0).all()
    out=dict(cases=len(keys),seed=SEED,bootstrap=draws,max_column_drift=float(drift.max()),
             p95_column_drift=float(np.quantile(drift,.95)))
    for tag,which in [('changed',flips),('unchanged',~flips),('all',np.ones(500,dtype=bool))]:
        nn,bb,aa=[v.sum(1) for v in (n,b,a)]
        take=which & (nn>0)
        z=estimate(groups[take],nn[take],bb[take],aa[take],draws)
        z.update(decisions=int(which.sum()),empty=int((which & ~take).sum()),
                 equal_decision_rel=float((aa[take]/nn[take]).mean()/(bb[take]/nn[take]).mean()-1),
                 confident_wrong=[int(wb[take].sum()),int(wa[take].sum())])
        for name,cols in [('partner',[1]),('enemy',[0,2])]:
            z[name]=effect(*(v[take][:,cols] for v in (n,b,a)))
        out[tag]=z
    out['gate']=out['changed']['rel']<0 and out['unchanged']['rel']<=.005
    return out


if __name__=='__main__':
    print(json.dumps(score(load(sys.argv[1]),load(sys.argv[2])),allow_nan=False))

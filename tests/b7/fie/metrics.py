"""Paired estimates by game. Score hidden survivors only, never padded or auxiliary rows."""
import numpy as np

SLICES=('enemy','partner','division+','moved','unmoved','last_third')


def paired(game,den,numer):
    ids,g=np.unique(game,return_inverse=True)
    w=np.bincount(g,weights=den)
    x=np.bincount(g,weights=numer)
    assert len(ids)>1 and w.sum()>0
    gain=x.sum()/w.sum()
    sd=np.std((x-gain*w)/w.mean(),ddof=1)
    se=sd/np.sqrt(len(w))
    # Same game draws for both arms, including empty slice clusters.
    rng=np.random.default_rng(93480121)
    vals=[]
    for _ in range(8):
        idx=rng.integers(0,len(ids),size=(512,len(ids)),dtype=np.int32)
        bottom=w[idx].sum(1)
        vals.extend((x[idx].sum(1)[bottom>0]/bottom[bottom>0]).tolist())
    assert len(vals)>=4000
    return dict(gain=float(gain),se=float(se),sd=float(sd),games=int((w>0).sum()),clusters=len(ids),
                n=int(w.sum()),ci=np.quantile(vals,[.025,.975]).tolist())


def distribution(prob,y):
    p=prob[np.arange(len(y)),y]
    assert np.isfinite(prob).all() and prob.min()>=0 and (p>0).all(),'invalid probabilities'
    assert np.max(np.abs(prob.sum(1)-1))<1e-5,'row sum'
    correct=prob.argmax(1)==y
    top=prob.max(1)
    b=np.minimum((top*15).astype(int),14)
    ece=np.abs(np.bincount(b,weights=correct.astype(float)-top)).sum()/len(top)
    return -np.log(p.astype(float)),(top>.8)&~correct,float(ece)


def evaluate(keys,live,moved,y,prob):
    root,token=np.where(live)
    assert prob.shape==(len(root),12) and (y[live]>=0).all()
    loss,errors,ece=distribution(prob,y[live])
    count=np.bincount(root,minlength=len(keys))
    aggregate=lambda x: np.bincount(root,weights=x,minlength=len(keys))
    mask=token//25==1
    take=moved[live]>0
    late=keys[root,1]*3>=keys[root,3]*2
    slices=(~mask,mask,y[live]>=9,take,~take,late)
    totals={'piece':(count,aggregate(loss)),'decision':((count>0).astype(int),aggregate(loss)/count.clip(min=1))}
    for name,m in zip(SLICES,slices,strict=True):
        totals[name]=(aggregate(m),aggregate(m*loss))
    return totals,aggregate(errors),ece


def score(keys,live,moved,y,candidate,base,best):
    g=keys[:,0]
    a,err,ece=evaluate(keys,live,moved,y,candidate)
    report=dict(confident_errors=int(err.sum()),ece=ece,vs={},drift=[])
    for label,ref in [('b3-1',base),('internal_best',best)]:
        b,old,old_ece=evaluate(keys,live,moved,y,ref)
        vs=dict(confident_errors=int(old.sum()),ece=old_ece)
        for name,(w,l) in a.items():
            u,z=b[name]
            assert np.array_equal(w,u)
            value=paired(g,w,z-l)
            value.update(baseline=float(z.sum()/w.sum()),nll=float(l.sum()/w.sum()))
            vs[name]=value
            if name in SLICES and value['gain'] < -3*value['se']:
                report['drift'].append([label,name])
        diff=paired(g,np.ones(len(g)),err-old)
        vs['error_change']=diff
        if diff['ci'][0]>0:
            report['drift'].append([label,'confident_errors'])
        report['vs'][label]=vs
    return report

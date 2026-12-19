"""Fit a single global temperature and HV1 share on the reserved j0 block only."""
import numpy as np
import torch
from statistics import NormalDist

TEMPS=(.96,.98,1.,1.02,1.04,1.06,1.08,1.10,1.14,1.18,1.22,1.30,1.40,1.55)
KEEP=(0.,.015,.03,.05,.08,.12,.20)


def restrict(hand,base):
    a=hand*(base>0)
    assert (a.sum(-1)>0).all()
    return a/a.sum(-1,keepdim=True)


def adjust(pred,hand,temp,keep):
    scaled=pred.pow(1./temp)
    scaled=scaled/scaled.sum(-1,keepdim=True)
    return scaled*(1-keep)+restrict(hand,pred)*keep


def evaluate_loss(prob,y,root_weight):
    q=prob.gather(1,y[:,None]).squeeze(1)
    assert (q>0).all() and torch.isfinite(q).all()
    nll=-q.log()
    top,rank=prob.max(1)
    return dict(piece=float(nll.double().mean()),decision=float((nll*root_weight).double().sum()/root_weight.sum()),
                errors=int(((top>.8)&(rank!=y)).sum()))


def bound(counts,base):
    assert len(counts)==len(base)==400
    z=NormalDist().inv_cdf(1-.05/(len(TEMPS)*len(KEEP)))
    diff=counts-.95*base
    return float(diff.sum()+z*np.sqrt(len(diff))*diff.std(ddof=1))


def mistakes(prob,y,game):
    top,rank=prob.max(1)
    return np.bincount(game[((top>.8)&(rank!=y)).numpy()],minlength=400)


@torch.inference_mode()
def fit(data,pred,robust=False):
    assert data.role=='cal' and data.games==400 and len(data.parts)==1
    a=data.parts[0]
    assert set(a.keys[:,0].tolist())==set(range(9400,9800))
    live=a.live
    y=a.y[live]
    base=a.p[live]
    q=torch.from_numpy(pred)
    assert q.shape==base.shape and torch.equal(q>0,base>0)
    weights=(1/live.sum(1).clamp_min(1)).repeat_interleave(live.sum(1))
    old=evaluate_loss(base,y,weights)
    game=np.repeat(a.keys[:,0].numpy()-9400,live.sum(1).numpy())
    errors=mistakes(base,y,game)
    assert errors.sum()==old['errors']
    hand=restrict(a.x[...,12:24][live],q)
    results=[]
    for t in TEMPS:
        x=q.pow(1./t)
        x=x/x.sum(-1,keepdim=True)
        for keep in KEEP:
            z=x*(1-keep)+hand*keep
            now=evaluate_loss(z,y,weights)
            if robust:
                now['upper']=bound(mistakes(z,y,game),errors)
            margin=min(old[k]-now[k] for k in ['piece','decision'])
            results.append(dict(temp=t,keep=keep,gain=margin,**now))
    # A small fixed reserve protects the independent 1.02x gate against noise.
    legal=[x for x in results if x['errors']<=old['errors']*.95]
    if robust:
        legal=[x for x in results if x['upper']<=0]
    elif not legal:
        legal=[x for x in results if x['errors']<=old['errors']*1.02]
    assert legal,'no calibration meets the error guard on the reserved block'
    choice=max(legal,key=lambda x:(x['gain'],-x['errors'],-x['keep']))
    return dict(choice=choice,base=old,grid=results,simultaneous=robust,
                used_reserve=choice['errors']<=old['errors']*.95)


def posterior(pred,hand,base,chosen):
    q=adjust(pred,hand,chosen['temp'],chosen['keep'])
    if chosen.get('incumbent',False):
        assert torch.equal(base>0,q>0)
        q=(2*q+base)/3
    return q


def apply(data,pred,chosen):
    assert data.role in ('h5','h6','train')
    part=data.parts[0]
    assert len(data.parts)==1
    p=torch.from_numpy(pred)
    y=posterior(p,part.x[...,12:24][part.live],part.p[part.live],chosen)
    assert torch.equal(y>0,p>0) and torch.max(torch.abs(y.sum(1)-1))<1e-5
    return y.numpy()

"""Causal, public-only feature assembly. Labels are opened separately in cache.py."""
import numpy as np
import torch

ROOT_DTYPE=np.dtype([('info','<i2',(100,8)),('live','<f4',(75,320))])
K=8
SLOTS=np.arange(75)
RANKS=np.arange(12)
SIDE=SLOTS//25


class EventIndex:
    """Index a public tape by (game offset, original owner/slot, ply)."""
    def __init__(self,keys,events):
        self.events=events
        starts=np.unique(keys[:,4]).astype(np.int64)
        assert starts[0]==0
        pos=np.arange(len(events))
        off=starts[np.searchsorted(starts,pos,side='right')-1]
        t=pos-off
        assert t.max(initial=0)<65536
        row,role=np.nonzero(events[:,:2]>=0)
        code=(off[row]*100+events[row,role])*65536+t[row]
        order=np.argsort(code)
        self.code=code[order]
        self.row=row[order]

    def get(self,keys):
        _,ply,view,_,offset=keys.astype(np.int64).T
        absolute=(SLOTS+(view[:,None]+1)*25)%100
        token=offset[:,None]*100+absolute
        stop=token*65536+ply[:,None]
        pos=np.searchsorted(self.code,stop,side='left')[...,None]-np.arange(1,K+1)
        safe=pos.clip(min=0)
        code=self.code[safe]
        valid=(pos>=0)&((code>>16)==token[...,None])
        t=np.where(valid,code%65536,-1)
        assert np.all(t<ply[:,None,None])
        e=self.events[self.row[safe]].copy()
        e[~valid]=0
        return e,valid,t


def view_arrays(info,view,event,valid):
    """Convert public absolute addresses to the three hidden seats plus own visible seat."""
    ids=(SLOTS[None,:]+(view[:,None]+1)*25)%100
    attack=event[...,0]==ids[...,None]
    other=np.where(attack,event[...,1],event[...,0])
    peer=(other+(3-view[:,None,None])*25)%100
    peer=np.where(valid&(other>=0),peer,-1)
    ranks=info[np.arange(len(view))[:,None,None],peer.clip(min=0),4]
    known=np.where(peer>=0,ranks,-1)
    return attack,peer,known


def history(info,keys,events,geo,dist):
    e,m,t=events
    attack,peer,known=view_arrays(info,keys[:,2],e,m)
    a,b=geo[e[...,2]],geo[e[...,3]]
    owner=geo[info[:,:75,1],0,None]
    # Raw events contain no ranks. A visible counterpart can be used at the present root.
    outcome=e[...,4]
    age=keys[:,1,None,None]-t
    steps=dist[e[...,2],e[...,3],0].clip(0,10)
    vals=[np.ones_like(t),attack,peer>=0,outcome==1,outcome==2,outcome==3,
          np.log1p(age),np.log1p(t.clip(0)),steps,a[...,1],a[...,2],b[...,1],b[...,2],
          a[...,0]==owner,b[...,0]==owner,b[...,0]<0,a[...,4],b[...,4],b[...,3]==1,
          known>=0,known,known>=9,known==2,known==1,peer>=75]
    seq=np.stack(vals,axis=-1).astype('f')
    seq*=m[...,None]
    return seq,attack,peer


def relation(info,events,attack,peer,dist):
    """A log prior over attention edges. Content logits remain learned."""
    e,m,_=events
    n=info[:,:75,0]
    i=n[:,:,None].clip(min=0)
    j=n[:,None,:].clip(min=0)
    live=(n[:,:,None]>=0)&(n[:,None,:]>=0)
    edge=np.broadcast_to(np.where(SIDE[:,None]==SIDE[None,:],np.log(3.),0.),live.shape).astype('f')
    near=(dist[i,j,0]==1)&live
    rail=(dist[i,j,1]==1)&live&~near
    edge[rail]=np.log(3.)
    edge[near]=np.log(9.)
    # One interaction can eliminate one or both endpoints. Keep both directions.
    row,src,k=np.nonzero(m&(peer>=0)&(peer<75))
    tgt=peer[row,src,k]
    edge[row,src,tgt]=np.where(e[row,src,k,4]==3,np.log(150.),
                               np.where(attack[row,src,k],np.log(75.),np.log(50.)))
    return edge


def items(raw,keys,index,geo,dist):
    info=raw['info']
    packed=info[:,:75]
    n,origin,bits,moves,known,active,lost,quiet=np.moveaxis(packed,-1,0)
    visible=(n>=0)&(known>=0)
    live=(n>=0)&~visible
    assert np.all((~live)|(active>0))
    support=(bits[...,None]&(1<<RANKS))>0
    assert not np.any((active>0)&(n<0)&support[...,0])
    g=geo[origin]
    event=index.get(keys)
    seq,attack,peer=history(info,keys,event,geo,dist)
    edges=relation(info,event,attack,peer,dist)
    # No game identifier, future lengths, truth, or outcomes past the visible prefix.
    properties=np.stack([n>=0,visible,active,moves>0,np.log1p(moves),lost>=0,quiet,
                         g[...,1],g[...,2],g[...,4],g[...,3]==2,
                         np.broadcast_to(keys[:,1,None],n.shape)],-1)
    roles=np.broadcast_to(np.eye(3,dtype='f')[SIDE],(*n.shape,3))
    start=np.broadcast_to(np.eye(25,dtype='f')[SLOTS%25],(*n.shape,25))
    x=np.concatenate([raw['live'][...,:314],properties,support,roles,start,seq.reshape(len(n),75,-1)],axis=2,dtype='f')
    return x,edges,live,support


def rank_bases(info,static,live,support,stock):
    # HV3 predicts live rows. Anchor dead rows to the remaining expected counts
    # on public casualty masks before applying a learned full-seat projection.
    p=torch.from_numpy(static[...,:12].copy())
    bits=torch.from_numpy(support)
    active=torch.from_numpy(info[:,:75,5].copy()).bool()
    victim=active & torch.from_numpy(info[:,:75,0].copy()<0)
    known=active & ~victim & ~torch.from_numpy(live)
    p[known]=bits[known].float()
    assert not (p<0).any() and torch.isfinite(p).all()
    assert torch.equal(p>0,bits&((active&~victim).unsqueeze(-1)))
    assert torch.allclose(p.sum(-1)[active&~victim],torch.ones_like(p[...,0][active&~victim]),atol=2e-6)
    target=stock-p.view(-1,25,12).sum(1,keepdim=True)
    d=(bits & victim.unsqueeze(-1)).float().view(-1,25,12)
    for _ in range(12):
        d=d*(target.clamp_min(1e-5)/d.sum(1,keepdim=True).clamp_min(1e-9))
        d=d/d.sum(-1,keepdim=True).clamp_min(1e-12)
    p+=d.view(-1,75,12)
    p[~active]=stock/25
    assert torch.allclose(p.sum(-1),torch.ones_like(p[...,0]),atol=2e-6)
    return p.numpy()

"""Apply fixed, source-sealed B7 checkpoints without importing labels into the player."""
from pathlib import Path
import json
from time import perf_counter
import torch
import numpy as np
from cache import BASE,Data,read,digest
from nets import model,project,random_inputs
from calibration import posterior

RUNS=BASE/'runs'


def load_member(name,label):
    folder=RUNS/name
    cfg=read(folder/'config.json')
    state=torch.load(folder/label/'model.pt',map_location='cpu',weights_only=True)
    assert state['d']==cfg['d'] and state['route']==cfg['route'] and state['steps']==cfg['project_steps']
    net=model(cfg,state['dim'])
    net.load_state_dict(state['state'])
    return net.eval(),state


def members(cfg,control=False):
    return [load_member(name,'control' if control else label) for name,label in cfg['members']]


def adjust_batch(x,edges,base,net,state,rng):
    z=((x-state['mean'])*state['scale']).clamp(-6,6)
    if rng is not None:
        z,edges=random_inputs(z,edges,rng)
    return project(base,net(z,edges),state['stock'],state['steps'])


def infer(x,edges,base,ensemble,rng=None):
    # Public inference interface. Neither y nor a record key is accepted.
    ps=[adjust_batch(x,edges,base,net,state,rng) for net,state in ensemble]
    q=torch.stack(ps).mean(0) if len(ps)>1 else ps[0]
    assert torch.equal(q>0,base>0) and torch.isfinite(q).all() and torch.max(abs(q.sum(-1)-1))<1e-5
    return q


@torch.inference_mode()
def predict(data,ensemble,control=False,cal=None,reduce=False):
    rng=torch.Generator().manual_seed(93480627) if control else None
    results=[]
    total,count=0.,0
    for x,edges,base,y,active,live in data.batches(128,False):
        q=infer(x,edges,base,ensemble,rng)[live]
        if cal:
            q=posterior(q,x[...,12:24][live],base[live],cal)
        assert (q.gather(1,y[live].view(-1,1))>0).all()
        if reduce:
            total-=float(q.gather(1,y[live].view(-1,1)).log().double().sum())
            count+=len(q)
        else:
            results.append(q.numpy())
    return total/count if reduce else np.concatenate(results)


@torch.inference_mode()
def timing(data,ensemble,cal):
    threads=torch.get_num_threads()
    torch.set_num_threads(1)
    times=[]
    for j in range(144):
        x,e,p,_,_,_live=data.parts[0].batch(torch.tensor([j]))
        begin=perf_counter()
        q=infer(x,e,p,ensemble)
        if cal:
            q=posterior(q[_live],x[...,12:24][_live],p[_live],cal)
        if j>=16:
            times.append((perf_counter()-begin)*1000)
    torch.set_num_threads(threads)
    return float(np.mean(times))


def model_files(select):
    files=[]
    for name,label in select:
        p=RUNS/name
        # A doubled-data refit has two member folders under a single joint card.
        group=p.parent if p.parent.name=='wide01' and p.name in ('m1','m2') else p
        files.extend([p/'config.json',group/'card.json',group/'prediction.npy',p/label/'model.pt',p/label/'prediction.npy',
                      p/'control/model.pt',p/'control/prediction.npy'])
    return sorted(set(files))

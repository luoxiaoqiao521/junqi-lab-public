"""A fixed-epoch fit or its matched feature-permutation negative control."""
import json
import os
from pathlib import Path
import sys
from time import perf_counter
import numpy as np
import torch

from cache import Data,read
from nets import model,project,random_inputs


def forward(net,batch,norm,cfg,stock,control=None):
    x,e,p,y,active,live=batch
    mean,scale=norm
    x.sub_(mean).mul_(scale).clamp_(-6,6)
    if control is not None:
        x,e=random_inputs(x,e,control)
    z=net(x,e)
    a=project(p,z,stock,cfg['project_steps'])
    assert torch.isfinite(a).all() and (a.sum(-1)-1).abs().max()<1e-5
    correct=a.gather(-1,y.unsqueeze(-1)).squeeze(-1)
    assert (correct>0).all(),'true identity lost'
    return a,correct


def fit(cfg,net,train,norm,seed,control):
    opt=torch.optim.AdamW(net.parameters(),lr=cfg['lr'],weight_decay=.01)
    schedule=torch.optim.lr_scheduler.CosineAnnealingLR(opt,cfg['epochs'],eta_min=cfg['lr']*.1)
    steps=[]
    average=None
    for epoch in range(cfg['epochs']):
        start=perf_counter()
        net.train()
        total=live_loss=aux_loss=0.
        count=survivors=casualties=0
        for batch in train.batches(cfg['batch'],True):
            active=batch[4]
            _,correct=forward(net,batch,norm,cfg,train.stock,control)
            # Same unit weight on every eligible token, including hidden casualties.
            # Public one-hot rows have exactly zero loss and zero derivative.
            term=-correct.log()
            loss=(term*active).sum()
            # Known public singleton rows have zero loss. Casualties have unit
            # auxiliary weight. No auxiliary label participates in evaluation.
            survivor=batch[5]
            other=active & ~survivor
            live_loss+=float((term.detach()*survivor).sum())
            aux_loss+=float((term.detach()*other).sum())
            survivors+=int(survivor.sum())
            casualties+=int(other.sum())
            opt.zero_grad(set_to_none=True)
            (loss/(cfg['batch']*75)).backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(),2.,error_if_nonfinite=True)
            opt.step()
            total+=float(loss.detach())
            count+=int(active.sum())
        schedule.step()
        if cfg.get('average_final') and epoch>=3:
            assert cfg['epochs']==6
            average=average_weights(average,net,epoch-2)
        steps.append(dict(epoch=epoch+1,nll=total/count,tokens=count,seconds=perf_counter()-start,
                          live_nll=live_loss/survivors,aux_nll=aux_loss/max(1,casualties),aux_weight=1.,
                          survivors=survivors,auxiliary_with_known=casualties))
        print(json.dumps(dict(epoch=epoch+1,seed=seed,seconds=steps[-1]['seconds'])),file=sys.stderr,flush=True)
    if average is not None:
        net.load_state_dict(average)
    return steps


@torch.no_grad()
def average_weights(acc,net,n):
    state=net.state_dict()
    assert (acc is None)==(n==1)
    if n==1:
        return {k:t.clone() for k,t in state.items()}
    for k,t in state.items():
        acc[k].lerp_(t,1./n)
    return acc


@torch.inference_mode()
def evaluate(cfg,net,norm,data,control=None,output=False):
    net.eval()
    losses=0.
    rows=0
    chunks=[]
    drift=[]
    for batch in data.batches(cfg['batch'],False):
        live=batch[-1]
        a,correct=forward(net,batch,norm,cfg,data.stock,control)
        losses+=float(-(correct.log()*live).sum())
        rows+=int(live.sum())
        if output:
            assert torch.equal(a>0,batch[2]>0),'support changed'
            drift.append((a.view(-1,3,25,12).sum(2)-data.stock).abs().amax((1,2)).numpy())
            chunks.append(a[live].numpy())
    if not output:
        return losses/rows
    pred=np.concatenate(chunks)
    assert len(pred)==rows
    return pred,losses/rows,np.quantile(np.concatenate(drift),[.5,.95,1.]).tolist()


def elapsed(timer):
    start=perf_counter()
    def done(key):
        nonlocal start
        timer[key]=perf_counter()-start
        start=perf_counter()
    return done


def run(config,label):
    cfg=read(config)
    folder=config.parent/label
    folder.mkdir(exist_ok=False)
    torch.set_num_threads(cfg['threads'])
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    if cfg.get('skip_fill',False):
        torch.utils.deterministic.fill_uninitialized_memory=False
    control=label=='control'
    gen=torch.Generator().manual_seed(93480121) if control else None
    seed=cfg['seeds'][0] if control else int(label[4:])
    torch.manual_seed(seed)
    timer={}
    tick=elapsed(timer)
    from wide import training
    train=training(cfg)
    assert train.games==cfg['games']
    dev=Data(['h5'],'h5')
    norm=train.normalization()
    net=model(cfg,train.dim)
    tick('open')
    history=fit(cfg,net,train,norm,seed,gen)
    tick('training')
    net.eval()
    model_data=dict(state=net.state_dict(),mean=norm[0],scale=norm[1],stock=train.stock,dim=train.dim,
                    seed=seed,route=cfg['route'],d=cfg['d'],steps=cfg['project_steps'])
    torch.save(model_data,folder/'model.pt')
    pred,nll,drift=evaluate(cfg,net,norm,dev,gen,True)
    np.save(folder/'prediction.npy',pred)
    tick('eval')
    # In an ensemble the complete final model is already scored on every
    # train root in calibrate_run.evidence. Keep all epoch loss statistics.
    train_nll=gap=None
    if cfg.get('group_gap_only'):
        assert cfg['train_member'] and len(cfg['members'])>1
    else:
        train_nll=evaluate(cfg,net,norm,train,gen)
        gap=nll-train_nll
        tick('train_eval')
    result=dict(seed=seed,control=control,params=sum(p.numel() for p in net.parameters()),
                history=history,train_nll=train_nll,nll=nll,gap=gap,ensemble_gap_only=gap is None,
                drift=drift,stages=timer,threads=torch.get_num_threads())
    with (folder/'metrics.json').open('x') as f:
        json.dump(result,f,indent=1,allow_nan=False)


if __name__=='__main__':
    run(Path(sys.argv[1]),sys.argv[2])

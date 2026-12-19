"""Fit one joint hidden-identity residual. Training inputs contain only j0 prefixes."""
import json
from pathlib import Path
import struct
import sys
import numpy as np
import torch
from torch import nn

F,H,U,C,ITERS,EPOCHS,BATCH=320,64,48,12,6,6,128
SEEDS=(1,2,3)
MAGIC=0x4a514a31


def nonempty(total):
    # Empty padding is exactly zero. Repeated division by a tiny epsilon
    # on those rows can overflow backward even though the forward pass is zero.
    return torch.where(total>0,total,torch.ones_like(total))


def normalize_rows(q):
    return q/nonempty(q.sum(-1,keepdim=True))


def project(base,shift):
    q=normalize_rows(base*torch.exp(shift))
    target=base.sum(2,keepdim=True)
    for _ in range(ITERS):
        q=normalize_rows(q*(target/nonempty(q.sum(2,keepdim=True))))
    return q


def context(h,live):
    # Relative clockwise seat order: enemy, partner, enemy. Own pieces are
    # visible to the listener, so there is no fourth hidden seat to summarize.
    s=(h*live).sum(2)/live.sum(2).clamp_min(1)
    left,partner,right=s.unbind(1)
    ally=torch.stack((right,torch.zeros_like(partner),left),1)
    rivals=torch.stack((partner,(left+right)*.5,partner),1)
    return torch.cat((s,ally,rivals),dim=2)


class Joint(nn.Module):
    def __init__(self):
        super().__init__()
        self.hidden=nn.Linear(F,H)
        self.local=nn.Linear(H,U)
        self.seats=nn.Linear(3*H,U,bias=False)
        self.output=nn.Linear(U,C)
        self.dropout=nn.Dropout(.08)
        nn.init.zeros_(self.output.weight)
        nn.init.zeros_(self.output.bias)

    def forward(self,x,base):
        live=(base.sum(-1,keepdim=True)>0).to(x.dtype)
        h=self.dropout(torch.relu(self.hidden(x)))
        c=self.seats(context(h,live)).unsqueeze(2)
        y=torch.relu(self.local(h)+c)
        shift=3.*torch.tanh(self.output(y)/3.)
        return project(base,shift)

    def save(self,f):
        for tensor in (self.hidden.weight.T,self.hidden.bias,self.local.weight.T,self.seats.weight.T,
                       self.local.bias,self.output.weight.T,self.output.bias):
            z=tensor.detach().contiguous().numpy()
            assert np.isfinite(z).all()
            z.astype('<f4',copy=False).tofile(f)


def read_train(prefix,description):
    # Metadata determines groups only. It is never concatenated to x.
    meta=np.fromfile(prefix+'.keys',dtype='<i4').reshape(-1,4)
    raw=np.memmap(prefix+'.x',mode='r',dtype='<f4').reshape(-1,F+1)
    labels=np.fromfile(prefix+'.y',dtype='u1')
    n=meta.shape[0]
    assert description['features']==F and description['roots']==n and description['games']==1600
    assert len(raw)==len(labels)==description['rows']==meta[:,3].sum()
    assert (meta[:,0]>=9400).all() and (meta[:,0]<11000).all()
    assert (meta[:,1]>=0).all() and (meta[:,2]>=0).all() and (meta[:,2]<4).all()
    assert (meta[:,3]>0).all() and (meta[:,3]<=75).all()
    assert len(np.unique(meta[:,:2],axis=0))==n
    root=np.repeat(np.arange(n),meta[:,3])
    slot=raw[:,0].astype(np.int64)
    assert np.array_equal(slot,raw[:,0]) and (slot>=0).all() and (slot<75).all()
    assert (np.diff(root*75+slot)>0).all() and (labels<C).all()
    assert (raw[np.arange(len(raw)),labels.astype(int)+1]>0).all()
    sums=np.zeros(F)
    squares=np.zeros(F)
    for begin in range(0,len(raw),16384):
        z=raw[begin:begin+16384,1:].astype(np.float64)
        assert np.isfinite(z).all()
        sums+=z.sum(0)
        squares+=(z*z).sum(0)
    mean=sums/len(raw)
    sd=np.sqrt(np.maximum(0,squares/len(raw)-mean*mean))
    inv=(1/np.maximum(.02,sd)).astype('<f4')
    mean=mean.astype('<f4')
    x=np.zeros((n,75,F),dtype='<f4')
    p=np.zeros((n,75,C),dtype='<f4')
    y=np.full((n,75),-1,dtype=np.int64)
    for begin in range(0,len(raw),16384):
        a=slice(begin,begin+16384)
        z=raw[a,1:]
        assert (z[:,:C]>=0).all() and np.max(np.abs(z[:,:C].sum(1)-1))<2e-6
        x[root[a],slot[a]]=np.clip((z-mean)*inv,-6,6)
        p[root[a],slot[a]]=z[:,:C]
        y[root[a],slot[a]]=labels[a]
    return (torch.from_numpy(x.reshape(n,3,25,F)),torch.from_numpy(p.reshape(n,3,25,C)),
            torch.from_numpy(y.reshape(n,3,25)),mean,inv,len(np.unique(meta[:,0])))


def fit(x,p,y,seed):
    torch.manual_seed(seed)
    net=Joint()
    opt=torch.optim.AdamW(net.parameters(),lr=.0025,weight_decay=.01)
    schedule=torch.optim.lr_scheduler.CosineAnnealingLR(opt,EPOCHS,eta_min=.00025)
    loss_history=[]
    for epoch in range(EPOCHS):
        batches=torch.randperm(len(x)).split(BATCH)
        total=torch.zeros(())
        count=0
        for ix in batches:
            target=y.index_select(0,ix)
            mask=target>=0
            prob=net(x.index_select(0,ix),p.index_select(0,ix))
            correct=prob.gather(-1,target.clamp_min(0).unsqueeze(-1)).squeeze(-1)
            loss=-(correct.clamp_min(1e-9).log()*mask).sum()
            opt.zero_grad(set_to_none=True)
            # A fixed denominator gives every real piece the same weight,
            # including pieces in the final short batch. Padding has zero weight.
            (loss/(BATCH*48)).backward()
            nn.utils.clip_grad_norm_(net.parameters(),2.,error_if_nonfinite=True)
            opt.step()
            total+=loss.detach()
            count+=int(mask.sum())
        schedule.step()
        assert torch.isfinite(total) and count==int((y>=0).sum())
        loss_history.append(float(total)/count)
        print(json.dumps(dict(seed=seed,epoch=epoch+1,batches=len(batches))),file=sys.stderr,flush=True)
    return net.eval(),loss_history


def main():
    prefix,summary,model,ref=sys.argv[1:]
    torch.set_num_threads(32)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    assert not Path(model).exists() and not Path(ref).exists()
    d=json.loads(Path(summary).read_bytes())
    x,p,y,mean,inv,games=read_train(prefix,d)
    assert games>=1590 and len(x)>=128
    traces=[]
    probs=[]
    with open(model+'.tmp','xb') as f:
        f.write(struct.pack('<8i',MAGIC,len(SEEDS),F,H,U,C,ITERS,EPOCHS))
        mean.tofile(f); inv.tofile(f)
        for seed in SEEDS:
            net,history=fit(x,p,y,seed)
            traces.append(history)
            net.save(f)
            with torch.inference_mode():
                probs.append(net(x[:128],p[:128]))
    prediction=torch.stack(probs).mean(0)
    test=prediction[y[:128]>=0].contiguous().numpy()
    assert np.isfinite(test).all() and np.max(np.abs(test.sum(-1)-1))<1e-5
    with open(ref,'xb') as f:
        test.astype('<f4',copy=False).tofile(f)
    Path(model+'.tmp').rename(model)
    print(json.dumps(dict(roots=len(x),rows=d['rows'],games=games,seeds=SEEDS,epochs=EPOCHS,
                          threads=torch.get_num_threads(),reference_rows=len(test),train_losses=traces),
                     allow_nan=False))


if __name__=='__main__':
    main()

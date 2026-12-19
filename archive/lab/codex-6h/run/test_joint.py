"""Synthetic invariants for the one registered joint model and the slice gate."""
from pathlib import Path
import json
import struct
import sys
import subprocess
from tempfile import TemporaryDirectory
import numpy as np
import torch
import joint_train as tr
import joint_score as stats


def reject(f):
    try:
        f()
    except AssertionError:
        return
    raise AssertionError('invalid input accepted')


def stats_cases():
    obs=[]
    oracle=[]
    for i in range(500):
        key=dict(index=2000+i%400,ply=i,mover=i%4)
        oracle.append(dict(**key,dir='h4',changed=int(i<328)))
        ratio=.99 if i<328 else 1.004
        obs.append(dict(**key,n=[1,1,2],base=[.5,1.,2.],net=[.5*ratio,ratio,2*ratio],
                        wrong_base=[0,0,0],wrong_new=[0,0,0],column_drift=0.))
    good=stats.score(obs,oracle,100)
    assert good['gate'] and abs(good['changed']['rel']+.01)<1e-9 and good['changed']['rows']==1312
    assert abs(good['unchanged']['rel']-.004)<1e-9 and good['all']['games']==400
    assert good['changed']['se_rel']<1e-12
    for x in obs[328:]:
        x['net']=[v*1.006 for v in x['base']]
    assert not stats.score(obs,oracle,30)['gate']
    for x in obs:
        x['net']=x['base']
    assert not stats.score(obs,oracle,30)['gate']
    reject(lambda:stats.score(obs[:-1],oracle,30))
    reject(lambda:stats.score(obs[::-1],oracle,30))
    reject(lambda:stats.score(obs,oracle[:-1]+oracle[:1],30))
    obs[0]['net']=[0,float('nan'),0]
    reject(lambda:stats.score(obs,oracle,30))


def contexts():
    h=torch.tensor([[[[1.],[7.]],[[2.],[8.]],[[3.],[5.]]]])
    mask=torch.tensor([[[[1.],[0.]],[[1.],[0.]],[[1.],[1.]]]])
    assert torch.equal(tr.context(h,mask),torch.tensor([[[1.,4.,2.],[2.,0.,2.5],[4.,1.,2.]]]))
    assert tr.context(h,mask*0).abs().sum()==0


def parity(root,cpp):
    prefix=str(root/'toy')
    rng=np.random.default_rng(1029)
    counts=[]
    raw=[]
    for i in range(128):
        occupied=sorted(rng.choice(75,1+i%13,replace=False))
        counts.append([9400+i,7,i%4,len(occupied)])
        for slot in occupied:
            p=rng.uniform(.05,1.,size=12)
            p[2:6]=0
            p/=p.sum()
            raw.append([slot,*p,*rng.standard_normal(tr.F-12)])
    np.asarray(counts,'<i4').tofile(prefix+'.keys')
    np.asarray(raw,'<f4').tofile(prefix+'.x')
    spec=dict(roots=128,rows=len(raw),features=tr.F,games=1600)
    np.zeros(len(raw),dtype='u1').tofile(prefix+'.y')
    x,p,y,mu,inv,_=tr.read_train(prefix,spec)
    np.ones(len(raw),dtype='u1').tofile(prefix+'.y')
    x2,p2,y2,_,_,_=tr.read_train(prefix,spec)
    assert torch.equal(x,x2) and torch.equal(p,p2) and not torch.equal(y,y2)
    np.full(len(raw),3,dtype='u1').tofile(prefix+'.y')
    reject(lambda:tr.read_train(prefix,spec))
    preds=[]
    with open(root/'net.bin','wb') as f:
        f.write(struct.pack('<8i',tr.MAGIC,3,tr.F,tr.H,tr.U,tr.C,tr.ITERS,tr.EPOCHS))
        mu.tofile(f); inv.tofile(f)
        for seed in tr.SEEDS:
            torch.manual_seed(seed)
            net=tr.Joint().eval()
            q=net(x,p)
            assert (q-p).abs().max()<2e-6
            torch.nn.init.normal_(net.output.weight,std=.1)
            changed=net(x,p)
            assert (q-changed).abs().max()>1e-4
            assert torch.equal(changed>0,p>0) and (changed.sum(-1)-(y>=0).float()).abs().max()<2e-6
            objective=-changed[...,0].clamp_min(1e-9).log().mean()
            objective.backward()
            assert all(torch.isfinite(v.grad).all() for v in net.parameters())
            preds.append(changed.detach())
            net.save(f)
    ref=torch.stack(preds).mean(0)[y>=0].numpy()
    ref.astype('<f4').tofile(root/'ref')
    if cpp:
        cmd=['data/derived/hv2/c6_jverify.exe','parity',str(root/'net.bin'),prefix,str(root/'ref'),'32']
        out=json.loads(subprocess.check_output(cmd,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
        assert out['max_error']<1e-4 and out['rows']==len(raw)
        return out['max_error']


if __name__=='__main__':
    torch.set_num_threads(1)
    stats_cases()
    contexts()
    with TemporaryDirectory() as tmp:
        err=parity(Path(tmp),'--cpp' in sys.argv)
    print(json.dumps(dict(synthetic=True,changed_and_unchanged=True,missing_rejected=True,
                          labels_disjoint=True,context=True,support=True,cpp_error=err)))

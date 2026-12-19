"""Run one registered experiment on the shared CPU lock, including its negative control."""
from pathlib import Path
from time import perf_counter,time
import json
import os
import subprocess
import sys
import numpy as np
import torch
from cache import BASE,RAW,Data,checked_split,digest,directory,prepare,read
from metrics import score,distribution,paired
from train import forward,elapsed,model

HERE=Path(__file__).parent


def children(config,cfg):
    labels=['seed'+str(s) for s in cfg['seeds']]+['control']
    for start in range(0,len(labels),2):
        a=[]
        for label in labels[start:start+2]:
            env=dict(os.environ,OMP_NUM_THREADS=str(cfg['threads']),MKL_NUM_THREADS=str(cfg['threads']))
            p=subprocess.Popen([sys.executable,'-B',HERE/'train.py',config,label],env=env,
                               stdout=sys.stderr,stderr=sys.stderr,stdin=subprocess.DEVNULL,
                               creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            a.append((p,label))
        errors=[label for p,label in a if p.wait()]
        if errors:
            raise RuntimeError('training failed: '+str(errors))
    return {name:read(config.parent/name/'metrics.json') for name in labels}


def prediction(run,truth):
    folder=BASE/'runs'/run
    seal=read(folder/'card.json')
    assert seal['panel']==truth
    assert digest(folder/'prediction.npy')==seal['prediction_sha']
    return np.load(folder/'prediction.npy')


def compare(folder,conf,parts,candidate,control,reference=None):
    assert len(parts)==1
    a=parts[0]
    keys=a.keys.numpy()
    live=a.live.numpy()
    base=a.p.numpy()[live]
    truth=digest((RAW/a.name).with_suffix('.json'))
    best=reference
    if best is None:
        best=base if conf['internal_best']=='b3-1' else prediction(conf['internal_best'],truth)
    y=a.y.numpy()
    b3=distribution(base,y[live])[0]
    low=b3.mean()
    diff=float(low-distribution(control,y[live])[0].mean())
    meta=read((RAW/a.name).with_suffix('.json'))
    assert abs(low-meta['hv3'])<1e-6
    assert candidate.shape==base.shape and np.array_equal(base>0,candidate>0)
    card=score(keys,live,a.moved.numpy(),y,candidate,base,best)
    main=card['vs']['b3-1']
    assert abs(main['decision']['baseline']-meta['decision'])<1e-6
    assert main['confident_errors']==meta['confident_errors']
    # Positive control from the actual two champion rows exported together.
    h1=distribution(a.x.numpy()[...,12:24][live],y[live])[0]
    assert abs(h1.mean()-meta['hv1'])<1e-6
    per_root=np.bincount(np.nonzero(live)[0],h1-b3,minlength=len(keys))
    card['b3_vs_hv1']=paired(keys[:,0],live.sum(1),per_root)
    np.save(folder/'prediction.npy',candidate)
    card.update(panel=truth,prediction_sha=digest(folder/'prediction.npy'),permutation_gain=diff,
                games=len(np.unique(keys[:,0])),roots=len(keys),pieces=len(base))
    return card


@torch.inference_mode()
def latency(folder,cfg,data):
    torch.set_num_threads(1)
    state=torch.load(folder/('seed'+str(cfg['seeds'][0]))/'model.pt',map_location='cpu',weights_only=True)
    net=model(cfg,state['dim'])
    net.load_state_dict(state['state'])
    net.eval()
    part=data.parts[0]
    values=[]
    for i in range(144):
        batch=part.batch(torch.tensor([i]))
        t=perf_counter()
        forward(net,batch,(state['mean'],state['scale']),cfg,state['stock'])
        if i>=16:
            values.append((perf_counter()-t)*1000.)
    return float(np.mean(values))*len(cfg['seeds'])


def decision(conf,card):
    v=card['vs']['b3-1']
    prior=card['vs']['internal_best']
    fields=('piece','decision')
    a=min(v[k]['gain'] for k in fields)
    b=min(v[k]['gain']-prior[k]['gain'] for k in fields)
    best=conf['internal_best']
    if max(abs(card['permutation_gain']),abs(card.get('raw_permutation_gain',0.)))>.002:
        return 'PERMUTATION_HALT',best,'explain feature permutation before any further fit'
    if a>b:
        best=conf['name']
    if v['piece']['gain']<.018 or prior['piece']['gain']<-.010:
        return 'ROUTE_BELOW_FLOOR',best,conf['fail']
    if conf.get('near_flat',False) and abs(prior['piece']['gain'])<prior['piece']['se']:
        return 'PLATEAU',best,'stop this variant line and move to the next eligible candidate'
    if a>=.035 and card['confident_errors']<=1.02*v['confident_errors'] and card['estimated_ms']<=20:
        return 'H5_READY',best,conf['success']
    if conf.get('kind')=='calibration':
        return 'H5_BLOCKED',best,conf['fail']
    return 'PROBE_POSITIVE',best,conf['success']


def status(conf,card,verdict,best,step,seconds):
    v=card['vs']['b3-1']
    w=card['vs']['internal_best']
    row=v['piece']
    incumbent=card if best==conf['name'] else None
    if best!='b3-1' and incumbent is None:
        incumbent=read(BASE/'runs'/best/'card.json')
    if incumbent:
        b=incumbent['vs']['b3-1']
        summary=f"piece {b['piece']['nll']:.6f}, decision {b['decision']['nll']:.6f}, errors {incumbent['confident_errors']}, ECE {incumbent['ece']:.5f}"
    else:
        summary=f"piece {row['baseline']:.6f}, decision {v['decision']['baseline']:.6f}, errors {v['confident_errors']}"
    blocker='permutation sentinel' if 'HALT' in verdict else ('inspect drift' if card['drift'] else 'none')
    k1=seconds if conf['kind']=='probe' and len(conf['seeds'])==1 else conf['standard_seconds']
    return (f"# B7 · {conf['name']} · {verdict}\n\ninternal_best = {best} ({summary})\n\n"
            f"Current h5 gain vs b3-1 {row['gain']:.6f} ± {row['se']:.6f} nat, by decision {v['decision']['gain']:.6f}. "
            f"Vs previous {w['piece']['gain']:.6f}. Partner {v['partner']['gain']:.6f}, division+ {v['division+']['gain']:.6f}. "
            f"Confident errors {card['confident_errors']} vs {v['confident_errors']}.\n\n"
            f"K1 standard probe {k1:.1f}s / 360s. Current run {seconds:.1f}s. K2 yes, input tapes unchanged. K3 no C++ exports yet, 0 missed checks.\n\n"
            f"Next 1. {step}. 2. {conf['then']}. Blockers: {blocker}. No match score yet.\n\n"
            f"[Current card](runs/{conf['name']}/card.json) · [Ledger](ledger.jsonl)")


def receipt(conf,card,seconds,times):
    verdict,best,step=decision(conf,card)
    v=card['vs']['b3-1']
    p=v['piece']
    value=dict(gain=p['gain'],decision=v['decision']['gain'],nll=p['nll'],partner=v['partner']['gain'],
               division_plus=v['division+']['gain'],confident_errors=card['confident_errors'],
               b3_errors=v['confident_errors'],permutation=card['permutation_gain'],estimated_ms=card['estimated_ms'],
               drift=card['drift'],elapsed=seconds)
    return dict(metric='h5 paired nll gain (nat)',value=value,SE=p['se'],stages=times,verdict=verdict,next=step,
                internal_best=best,card=card,status=status(conf,card,verdict,best,step,seconds))


def execute(config):
    cfg=read(config)
    folder=config.parent
    torch.set_num_threads(16)
    torch.set_num_interop_threads(1)
    start=float(os.environ['B7_LOCK_START'])
    stages=dict(startup=time()-start)
    tick=elapsed(stages)
    assert checked_split(cfg['parts'],'train')==cfg['games'] and checked_split(['h5'],'h5')==400
    cache_times=prepare(cfg['parts']+['h5'])
    tick('features')
    results=children(config,cfg)
    tick('fit_and_eval')
    dev=Data(['h5'],'h5')
    preds=[np.load(folder/name/'prediction.npy') for name in results if name!='control']
    control=np.load(folder/'control/prediction.npy')
    candidate=np.stack(preds).mean(0)
    card=compare(folder,cfg,dev.parts,candidate,control)
    card['python_forward_ms']=latency(folder,cfg,dev)
    # Offline proxy only. It cannot authorize a screen. The 64-game native
    # latency and node comparison is separate, after h6, parity and isolation.
    card['estimated_ms']=card['python_forward_ms']+cache_times['h5']*1000/dev.n
    card['native_timing_verified']=False
    card.update(models=results,feature_seconds=cache_times,games_trained=cfg['games'],
                raw={p:read(directory(p)/'ready.json')['raw'] for p in cfg['parts']+['h5']})
    tick('card')
    assert stages['card']<=60,'diagnostic card budget'
    with (folder/'card.json').open('x') as f:
        json.dump(card,f,indent=1,allow_nan=False)
    return receipt(cfg,card,time()-start,stages)


if __name__=='__main__':
    print(json.dumps(execute(Path(sys.argv[1])),allow_nan=False))

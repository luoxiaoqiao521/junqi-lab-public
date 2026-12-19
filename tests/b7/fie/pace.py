"""A single fixed-input replay after two full fit stages over 180 seconds."""
from pathlib import Path
from statistics import mean,stdev
import sys
import json
from dispatch import BASE,FENCE,history,read,launch

RUNS=BASE/'runs'


def register():
    rows=[r for r in history() if r['event']=='result' and r.get('stages',{}).get('fit_and_eval',0)>180]
    assert len(rows)==2 and {r['run'] for r in rows}=={'a01n4600','a01pair'}
    a=RUNS/'a01n4600'
    cfg=read(a/'config.json')
    leader=history()[-1]['internal_best']
    cfg.update(name='pace01',kind='engine',entry='pace.py',minutes=10,stop=FENCE.isoformat(),
               skip_fill=True,reference=[r['stages']['fit_and_eval'] for r in rows],
               hypothesis='Avoid redundant initialization of fully overwritten torch output buffers in the >180s paired fit stage. Require bitwise equality to the first 4600-game fit.',
               required='Both h5 predictions and all checkpoint tensors identical. Faster than both original stages and paired epoch saving >2 SE.',
               kill='one timed replay only; revert if equality or either speed test fails',
               risk='extra memory writes may cost less than normal CPU speed variation',
               success='use the exact speedup for subsequent fits only',fail='remove the option, retain original deterministic fill',
               then='evaluate an eligible A design and hold h6 for frozen selections',
               power=dict(kind='probe',n=6,sd=1.3,effect=1.5,expected=2.,
                          source='A01 4600 fit epoch ~30s (sample SD 1.21s). Hypothesis: redundant fills cost about 7%, or 2s.'))
    files=[a/'card.json',a/'config.json',RUNS/leader/'prediction.npy',RUNS/leader/'card.json']
    files.extend(a/s/f for s in ['seed1','control'] for f in ['model.pt','prediction.npy','metrics.json'])
    files.extend(BASE/'raw'/(s+'.json') for s in cfg['parts']+['h5'])
    return launch(cfg,sorted(set(files)))


def identical(a,b):
    import torch
    from cache import digest
    if digest(a/'prediction.npy')!=digest(b/'prediction.npy'):
        return False
    x,y=[torch.load(f/'model.pt',map_location='cpu',weights_only=True) for f in (a,b)]
    if x.keys()!=y.keys() or x['state'].keys()!=y['state'].keys():
        return False
    return all(torch.equal(x['state'][k],y['state'][k]) for k in x['state']) and all(
        torch.equal(x[k],y[k]) for k in ('stock','mean','scale'))


def epochs(folder):
    a,b=[read(folder/s/'metrics.json')['history'] for s in ('seed1','control')]
    assert len(a)==len(b)==6
    return [max(x['seconds'],y['seconds']) for x,y in zip(a,b,strict=True)]


def run(path):
    from iteration import execute
    cfg=read(path)
    row=execute(path)
    old=RUNS/'a01n4600'
    new=path.parent
    matches=all(identical(old/s,new/s) for s in ['seed1','control'])
    savings=[a-b for a,b in zip(epochs(old),epochs(new),strict=True)]
    se=stdev(savings)/len(savings)**.5
    sec=row['stages']['fit_and_eval']
    faster=sec<min(cfg['reference']) and mean(savings)>2*se
    use=matches and faster
    action=cfg['success'] if use else cfg['fail']
    best=cfg['internal_best']
    row['value'].update(same=matches,old=cfg['reference'],seconds=sec,epoch_saving=mean(savings),epoch_se=se)
    row.update(metric='paired train and evaluate, seconds, A01 frozen replay',SE=se,internal_best=best,
               verdict='KEEP_SPEED' if use else 'REVERT_SPEED',next=action)
    row['status']+=f"\n\nEngine replay. Full paired fit {cfg['reference']} → {sec:.2f}s. Equal {matches}. Epoch saving {mean(savings):.2f} ± {se:.2f}s. {action}. Ranking unchanged."
    return row


if __name__=='__main__':
    if sys.argv[1:] == ['register']:
        sys.exit(register())
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))

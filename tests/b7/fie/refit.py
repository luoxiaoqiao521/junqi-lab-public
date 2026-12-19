"""One prespecified doubled-data trial. No new architecture, epochs, or mixing search."""
from pathlib import Path
from time import time,perf_counter
import sys
import json
import os
from dispatch import BASE,FENCE,launch,read,create,history
from wide import PARTS,expanded_windows,budget
from correction import RECORD

RUNS=BASE/'runs'
NAME='wide01'


def register():
    from panels import complete
    assert complete('more01')['verdict']=='INCREMENT_SEALED'
    expanded_windows(PARTS)
    old=read(RUNS/'a01pair/config.json')
    base=complete('a01vote')
    assert base['verdict']=='H5_READY'
    select=base['card']['selection']
    assert select['incumbent'] and old['simultaneous']
    cfg={k:old[k] for k in ('epochs','route','d','lr','batch','project_steps','threads','feature_ms','standard_seconds')}
    previous=base['value']['gain']
    cfg.update(name=NAME,kind='calibration',entry='refit.py',torch=True,stop=FENCE.isoformat(),minutes=budget('refit'),
               games=9200,parts=PARTS,seeds=[1,2],members=[[NAME+'/m1','seed1'],[NAME+'/m2','seed2']],
               train_member=True,group_gap_only=True,skip_fill=True,simultaneous=True,incumbent=True,
               original=previous,hypothesis='Does doubling only the A01 training data improve a fixed calibrated two-seed plus HV3 vote by .010 nat on h5?',
               power=dict(n=400,sd=.05,effect=.010,expected=.010,kind='probe',
                          source='Last nested gains +.007134 over 2800 to 4600, .00996 per doubling, rounded to .010. Controller 01 fixed test.'),
               required='Additional .010 nat per piece vs a01vote, >=.035 vs b3-1 both metrics, <=1.02x errors and <=20ms; no selection on h6.',
               risk='Extra data may saturate, or the calibration upper bound may select a more diffuse mix on split 0.',
               kill='one locked point only, no early stopping, abort at the offline fence or any numeric, support or permutation violation',
               success='freeze for a single h6 evaluation before any combined test',
               fail='close data growth, no h6 or match for this refit',then='retain the original independent matched-cost candidate')
    winner=history()[-1]['internal_best']
    files=[RECORD,RUNS/'more01/result.json',RUNS/'a01pair/config.json']
    files.extend(RUNS/r/f for r in {winner,'a01vote'} for f in ['card.json','prediction.npy'])
    files.extend(BASE/'raw'/(p+'.json') for p in PARTS+['cal','h5'])
    return launch(cfg,files)


def fit_pair(cfg,folder,times):
    from iteration import children
    stats={}
    for seed in cfg['seeds']:
        path=folder/f'm{seed}'
        assert [NAME+'/'+path.name,'seed'+str(seed)]==cfg['members'][seed-1]
        path.mkdir(exist_ok=False)
        member=dict(cfg,seeds=[seed])
        create(path/'config.json',member)
        t=perf_counter()
        record=children(path/'config.json',member)
        times['fit_and_eval_'+str(seed)]=perf_counter()-t
        for r in record.values():
            assert len(r['history'])==6 and r['seed']==seed and r['threads']==16 and r['ensemble_gap_only']
        stats[str(seed)]=record
    return stats


def calibrate(cfg,folder,real,null):
    from calibrate_run import grid
    from cache import digest
    assert cfg['incumbent'] and cfg['simultaneous'] and len(cfg['members'])==2
    pair=folder/'grid'
    pair.mkdir(exist_ok=False)
    grid(pair,dict(cfg,incumbent=False),real,null)
    frozen=dict(cfg,frozen_grid=NAME+'/grid',grid_hash=digest(pair/'calibration.json'))
    return grid(folder,frozen,real,null)


def compare_to_original(folder,card):
    import numpy as np
    from cache import Data
    from iteration import prediction
    from metrics import distribution,paired
    part=Data(['h5'],'h5').parts[0]
    mask=part.live.numpy()
    labels=part.y.numpy()[mask]
    root=np.nonzero(mask)[0]
    reference=prediction('a01vote',card['panel'])
    actual=np.load(folder/'prediction.npy')
    before=distribution(reference,labels)[0]
    after=distribution(actual,labels)[0]
    return paired(part.keys[:,0].numpy(),mask.sum(1),np.bincount(root,weights=before-after,minlength=part.n))


def report(cfg,card,elapsed,times):
    from iteration import receipt
    result=receipt(cfg,card,elapsed,times)
    extra=card['vs_a01vote']
    delta=result['value']['gain']-cfg['original']
    assert abs(extra['gain']-delta)<1e-9
    result['value']['vs_a01vote']=extra
    if result['verdict']=='H5_READY' and delta<.010:
        result.update(verdict='BELOW_INCREMENT',next=cfg['fail'])
    best=result['internal_best']
    result['status']=(f"# B7 · {NAME} · {result['verdict']}\n\n"
            f"Internal best [{best}](runs/{best}/card.json). [Refit](runs/{NAME}/card.json). "
            f"H5 gain {result['value']['gain']:.6f}, additional {delta:.6f} ± {extra['se']:.6f} over a01vote. "
            "K1 147s. K2 only added tapes. K3 no misses.\n\n"
            f"Next 1. {result['next']}. 2. Preserve the original matched-cost screen. "
            f"Blocker: {'none' if result['verdict']=='H5_READY' else result['verdict']}.")
    return result


def run(path):
    import torch
    from cache import prepare
    from frozen import members
    from calibrate_run import evidence
    from train import elapsed
    cfg=read(path)
    folder=path.parent
    start=float(os.environ['B7_LOCK_START'])
    clocks=dict(startup=time()-start)
    tick=elapsed(clocks)
    torch.set_num_threads(24)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    expanded_windows(cfg['parts'])
    prepare(cfg['parts']+['h5'])
    tick('verify_cache')
    records=fit_pair(cfg,folder,clocks)
    tick('both_fits')
    real=members(cfg)
    null=members(cfg,True)
    choice,ctrl=calibrate(cfg,folder,real,null)
    tick('calibration')
    card=evidence(cfg,folder,real,choice,ctrl)
    tick('score')
    card.update(models=records,games_trained=cfg['games'],vs_a01vote=compare_to_original(folder,card))
    create(folder/'card.json',card)
    tick('card')
    assert clocks['card']<60
    return report(cfg,card,time()-start,clocks)


if __name__=='__main__':
    if sys.argv[1]=='register':
        sys.exit(register())
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))

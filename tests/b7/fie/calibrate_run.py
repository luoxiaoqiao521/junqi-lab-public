"""Choose global calibration on reserved j0 only, freeze, and score the h5 card."""
import sys
from pathlib import Path
from time import time

from dispatch import BASE,FENCE,HERE,launch,history,create,read
RUNS=BASE/'runs'


def grid(folder,cfg,real,shuffled):
    if 'frozen_grid' in cfg:
        from hashlib import sha256
        src=RUNS/cfg['frozen_grid']/'calibration.json'
        assert sha256(src.read_bytes()).hexdigest()==cfg['grid_hash']
        selection=read(src)
        assert selection['parts']==cfg['members']
        if cfg.get('incumbent'):
            assert len(selection['parts'])==2
            for k in ('real','shuffled'):
                selection[k]['choice']['incumbent']=True
            selection['method']='unchanged frozen two-seed calibration, then one equal incumbent vote'
            selection['grid_hash']=cfg['grid_hash']
            create(folder/'calibration.json',selection)
        else:
            with (folder/'calibration.json').open('xb') as out:
                out.write(src.read_bytes())
        return selection['real']['choice'],selection['shuffled']['choice']
    from cache import Data,prepare
    from frozen import predict
    from calibration import fit
    prepare(['cal'])
    data=Data(['cal'],'cal')
    robust=cfg.get('simultaneous',False)
    choice=fit(data,predict(data,real),robust)
    null=fit(data,predict(data,shuffled,True),robust)
    selection=dict(real=choice,shuffled=null,method='calibration on reserved split-0 only',parts=cfg['members'])
    create(folder/'calibration.json',selection)
    return choice['choice'],null['choice']


def saved_prediction(ensemble,control=False):
    import numpy as np
    files=[RUNS/n/('control' if control else label)/'prediction.npy' for n,label in ensemble]
    return np.stack([np.load(path) for path in files]).mean(0)


def evidence(cfg,folder,models,choice,null):
    import numpy as np
    from cache import Data
    from frozen import predict,timing
    from iteration import compare
    from calibration import apply
    from metrics import distribution
    from wide import training
    real=predict(training(cfg),models,cal=choice,reduce=True)
    dev=Data(['h5'],'h5')
    a=dev.parts[0]
    fixed=predict(dev,models)
    stored=saved_prediction(cfg['members'])
    diff=float(np.max(np.abs(fixed-stored)))
    assert diff<1e-5,'saved Python checkpoint failed replay'
    uncal_null=saved_prediction(cfg['members'],True)
    combined=apply(dev,fixed,choice)
    calibrated_null=apply(dev,uncal_null,null)
    # Also expose the stress case of transferring the real temperature to
    # an entirely different null model. It is not a matched refit.
    stress=apply(dev,uncal_null,choice)
    card=compare(folder,cfg,dev.parts,combined,calibrated_null)
    labels=a.y.numpy()[a.live.numpy()]
    raw=distribution(uncal_null,labels)[0]
    card['raw_permutation_gain']=float(card['vs']['b3-1']['piece']['baseline']-raw.mean())
    err=distribution(stress,labels)[0]
    card['transfer_to_null_gain']=float(card['vs']['b3-1']['piece']['baseline']-err.mean())
    card['selection']=choice
    card['null_selection']=null
    card['checkpoint_error']=diff
    card['train_nll']=real
    card['train_dev_gap']=card['vs']['b3-1']['piece']['nll']-real
    card['python_forward_ms']=timing(dev,models,choice)
    card['estimated_ms']=card['python_forward_ms']+cfg['feature_ms']
    card['native_timing_verified']=False
    return card


def run(config):
    import torch
    from train import elapsed
    from frozen import members
    from iteration import receipt
    import os
    cfg=read(config)
    torch.set_num_threads(24)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    start=float(os.environ['B7_LOCK_START'])
    timers=dict(startup=time()-start)
    tick=elapsed(timers)
    if cfg.get('train_member'):
        from iteration import children
        record=children(config,cfg)
        tick('fit_and_eval')
    real=members(cfg)
    null=members(cfg,True)
    choice,ctrl=grid(config.parent,cfg,real,null)
    tick('calibration')
    card=evidence(cfg,config.parent,real,choice,ctrl)
    if cfg.get('train_member'):
        card['models']=record
    tick('score')
    create(config.parent/'card.json',card)
    return receipt(cfg,card,time()-start,timers)


def register(source,name,frozen_grid=None):
    from frozen import model_files
    old=read(RUNS/source/'config.json')
    card=read(RUNS/source/'card.json')
    assert abs(card['permutation_gain'])<=.002
    assert old['games']>=1600
    fields=card['vs']['b3-1']
    g=min(fields[k]['gain'] for k in ('piece','decision'))
    expected=g-.005
    chosen=[[source,'seed'+str(seed)] for seed in old['seeds']]
    first=next(x for x in history() if x['event']=='result' and x.get('card') and x['run']=='a01')
    cfg=dict(name=name,kind='calibration',entry='calibrate_run.py',torch=True,minutes=12,stop=FENCE.isoformat(),
             hypothesis=f'Global temperature and HV1 share on reserved j0 control the confidence drift of {source} without losing the required gain.',
             power=dict(n=400,sd=fields['piece']['sd'],effect=.035,expected=expected,kind='probe',
                        source=f'{source} smaller gain {g:.6f} nat; planning reserve .005 nat for smoothing given the observed confidence skew, uncertain.'),
             required='.035 nat both weighting schemes, at most 1.02x confident errors, <=20ms estimate',
             kill='any h5 loss/error/time gate failure blocks port. Halt for a permutation shift above .002 nat.',
             success='Freeze candidate before a single h6 gate',fail='attribute loss and select complementary route B',
             then='Only h6 winners proceed to C++ micro-gates and powered screen',
             risk='a single temperature may flatten well-identified pieces together with the overconfident ones',
             members=chosen,seeds=old['seeds'],games=old['games'],parts=old['parts'],standard_seconds=first['value']['elapsed'],
             feature_ms=first['card']['feature_seconds']['h5']*1000/first['card']['roots'])
    best=history()[-1]['internal_best']
    files=model_files(chosen)+[BASE/'raw'/(p+'.json') for p in old['parts']+['cal','h5']]
    if frozen_grid=='simultaneous':
        cfg.update(simultaneous=True,
                   hypothesis=f'Only change the calibration error constraint of {source}: require the 95% simultaneous upper bound on paired count excess over .95x on 400 reserved j0 games to be nonpositive. No fallback.',
                   risk='clustered sampling variation may understate layout shift; strong smoothing may flatten useful signals')
        cfg['power'].update(expected=g-.008,source=f'{source} {g:.6f} minus .008 smoothing reserve, typical j0 loss at conservative temperatures after pointwise reserve failed on h5.')
    elif frozen_grid:
        from hashlib import sha256
        grid_path=RUNS/frozen_grid/'calibration.json'
        assert read(RUNS/frozen_grid/'result.json.run.json')['status']=='failed'
        cfg.update(frozen_grid=frozen_grid,grid_hash=sha256(grid_path.read_bytes()).hexdigest(),
                   hypothesis=f"Score the already sealed {frozen_grid} temperature, without refitting or changing any example.")
        files.append(grid_path)
    if best!='b3-1':
        files.extend([RUNS/best/'card.json',RUNS/best/'prediction.npy'])
    return launch(cfg,sorted(set(files)))


if __name__=='__main__':
    import json
    if sys.argv[1]=='register':
        sys.exit(register(*sys.argv[2:]))
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))

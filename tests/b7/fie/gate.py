"""One sealed h6 evaluation per frozen candidate. No fitting or tuning on this path."""
from hashlib import sha256
from pathlib import Path
import json
import os
import sys
from time import time
from dispatch import BASE,HERE,FENCE,create,history,launch,native_files,read

RUNS=BASE/'runs'


def gates(card):
    ref=card['vs']['b3-1']
    return dict(piece=ref['piece']['gain']>=.035,decision=ref['decision']['gain']>=.035,
                errors=card['confident_errors']<=1.02*ref['confident_errors'],
                latency_estimate=card['estimated_ms']<=20.,permutation=abs(card['permutation_gain'])<=.002)


def freeze(name,selection):
    from frozen import model_files
    cfg=read(RUNS/selection/'config.json')
    card=read(RUNS/selection/'card.json')
    if cfg.get('games')==9200:
        from panels import complete
        from term import complete_gain
        record=complete(selection)
        assert record['verdict']=='H5_READY' and record['card']==card and complete_gain(selection)>=.01
    assert all(gates(card).values()),'not eligible to read h6'
    spec=read(RUNS/selection/'calibration.json')
    assert card['selection']==spec['real']['choice'] and card['null_selection']==spec['shuffled']['choice']
    files=model_files(cfg['members'])+[RUNS/selection/k for k in ('calibration.json','card.json','config.json')]
    model_sha=[sha256((RUNS/n/s/'model.pt').read_bytes()).hexdigest() for n,s in cfg['members']]
    ident=[model_sha,card['selection']['temp'],card['selection']['keep']]
    if card['selection'].get('incumbent'):
        ident.append('one_equal_b3_vote')
    identity=sha256(json.dumps(ident).encode()).hexdigest()
    for old in RUNS.glob('*/config.json'):
        assert read(old).get('frozen')!=identity,'already registered on h6'
    h5=card['vs']['b3-1']
    expected=min(h5[k]['gain'] for k in ('piece','decision'))
    files+=native_files()+[BASE/'raw01.exe',BASE/'raw01.build.json']
    if (BASE/'raw/h6.json').exists():
        files.append(BASE/'raw/h6.json')
    return launch(dict(name=name,entry='gate.py',kind='gate',minutes=15,torch=True,stop=FENCE.isoformat(),
                hypothesis=f'Frozen {selection} clears both identity and error gates on 400 untouched h6 games for HV3 screening',
                power=dict(n=400,sd=max(h5[k]['sd'] for k in ('piece','decision')),effect=.035,
                           expected=expected,source=f'paired h5: smaller of the two measured gains from {selection}',kind='probe'),
                risk='calibration from split 0 may fail to transfer to split 1',
                required='>=.035 nat both, errors <=1.02, estimate <=20ms, valid causal and permutation tests',
                kill='any failed gate; no h6 retries, no h6 parameter selection',
                success='only this frozen candidate is eligible for native parity, isolation, activation and timing',
                fail='do not port this candidate; continue based on h5 and the registered design only',
                members=cfg['members'],frozen=identity,selection=selection,model_sha=model_sha,
                standard_seconds=cfg['standard_seconds'],feature_ms=cfg['feature_ms'],
                tag='raw01',build=False,parts=[['h6','h6',4400,4800]]),sorted(set(files)))


def result(cfg,card,times):
    checks=gates(card)
    verdict='H6_PASS' if all(checks.values()) else 'H6_BLOCKED'
    if not checks['permutation']:
        verdict='PERMUTATION_HALT'
    v=card['vs']['b3-1']
    g=v['piece']
    value=dict(gain=g['gain'],decision=v['decision']['gain'],nll=g['nll'],partner=v['partner']['gain'],
               division_plus=v['division+']['gain'],confident_errors=card['confident_errors'],
               b3_errors=v['confident_errors'],permutation=card['permutation_gain'],estimated_ms=card['estimated_ms'],
               checks=checks,drift=card['drift'])
    next_step=cfg['success'] if verdict=='H6_PASS' else cfg['fail']
    live=cfg['internal_best']
    status=(f"# B7 · {cfg['selection']} · {verdict}\n\n"
            f"internal_best on h5: [{live}](runs/{live}/card.json). [Frozen h6 card](runs/{cfg['name']}/card.json).\n\n"
            f"h6 gains per piece {g['gain']:.6f}, per decision {value['decision']:.6f}. "
            f"Errors {value['confident_errors']} / {value['b3_errors']}. Estimated latency {value['estimated_ms']:.2f} ms.\n\n"
            f"K1 {cfg['standard_seconds']:.1f}s. K2 no existing tape re-exported. K3 no C++ exports yet, 0 missed checks.\n\n"
            f"Next 1. {next_step}. 2. No match before native checks. Blockers: {[k for k,t in checks.items() if not t]}.")
    return dict(metric='single frozen h6 evaluation',value=value,SE=g['se'],stages=times,verdict=verdict,
                next=next_step,internal_best=live,card=card,status=status)


def run(config):
    import torch
    from cache import prepare,Data,digest
    from calibration import apply
    from frozen import members,predict,timing
    from train import elapsed
    from iteration import compare
    from export import export
    cfg=read(config)
    folder=config.parent
    assert [digest(RUNS/n/s/'model.pt') for n,s in cfg['members']]==cfg['model_sha']
    times={'startup':time()-float(os.environ['B7_LOCK_START'])}
    tick=elapsed(times)
    torch.set_num_threads(16)
    torch.set_num_interop_threads(1)
    spec=read(RUNS/cfg['selection']/'calibration.json')
    chosen,control=spec['real']['choice'],spec['shuffled']['choice']
    if not (BASE/'raw/h6.json').exists():
        export(cfg)
    tick('native')
    prepare(['h6'])
    data=Data(['h6'],'h6')
    tick('features')
    models=members(cfg)
    orig=predict(data,models)
    a=apply(data,orig,chosen)
    null=apply(data,predict(data,members(cfg,True),True),control)
    tick('predict')
    # The immediate parent is obtained on the same forward pass. Do not evaluate
    # a separate, unqualified candidate on h6 for comparison.
    card=compare(folder,cfg,data.parts,a,null,reference=orig)
    card['reference']='same frozen model before calibration'
    card['frozen']=cfg['frozen']
    card['selection']=chosen
    card['python_forward_ms']=timing(data,models,chosen)
    card['estimated_ms']=card['python_forward_ms']+cfg['feature_ms']
    card['native_timing_verified']=False
    card['train_nll']=read(RUNS/cfg['selection']/'card.json')['train_nll']
    card['train_dev_gap']=card['vs']['b3-1']['piece']['nll']-card['train_nll']
    create(folder/'card.json',card)
    tick('card')
    assert times['card']<60
    return result(cfg,card,times)


if __name__=='__main__':
    if sys.argv[1]=='register':
        sys.exit(freeze(*sys.argv[2:]))
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))

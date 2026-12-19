"""Prespecified arithmetic mixtures of independently fitted models."""
import sys
from dispatch import BASE,FENCE,history,launch,read
from frozen import model_files
from probe import SETS

RUNS=BASE/'runs'


def bundle(name,sources,new_seed=None):
    assert len(sources)+(new_seed is not None)==2
    members=[]
    for source in sources:
        cfg=read(RUNS/source/'config.json')
        card=read(RUNS/source/'card.json')
        assert cfg['parts']==SETS[4600] and cfg['seeds']==[1]
        assert abs(card['permutation_gain'])<=.002 and card['estimated_ms']<=10.
        members.append([source,'seed1'])
    if new_seed==3:
        prev=read(RUNS/'a01pair/config.json')
        assert prev['members']==[['a01n4600','seed1'],['a01pair','seed2']]
        assert prev['parts']==cfg['parts'] and prev['route']==cfg['route']=='A'
        assert read(RUNS/'a01pair/card.json')['estimated_ms']*1.5<=20
        members.append(['a01pair','seed2'])
    files=model_files(members)
    ref=read(RUNS/'a01sim/config.json')
    incumbent=history()[-1]['internal_best']
    files.extend([RUNS/incumbent/'card.json',RUNS/incumbent/'prediction.npy'])
    files.extend([BASE/'raw'/(s+'.json') for s in cfg['parts']+['cal','h5']])
    spec=dict(name=name,kind='calibration',entry='calibrate_run.py',torch=True,minutes=15,stop=FENCE.isoformat(),
              hypothesis='A fixed equal mixture before the locked grid calibration reduces seed-specific overconfidence while retaining A01 gains.',
              power=dict(n=400,sd=.05,effect=.035,expected=.057,kind='probe',
                         source='a01sim h5 paired gain .060617. Leave .0036 uncertainty for a fixed two-model average. No screen inference.'),
              required='.035 nat both h5 metrics, confidence <=1.02x, <=20 ms including feature estimate',
              kill='fixed ensemble, stop for permutation >.002 absolute or any failed error, loss, time or support check',
              success='submit only the fixed h5 winner to h6 once',fail='do not port, document transfer and consider a distinct eligible design',
              then='port only a final h6 winner and check time on identical search settings',
              risk='both fits may share the same systematic error on unfamiliar layouts',
              games=4600,parts=cfg['parts'],standard_seconds=ref['standard_seconds'],feature_ms=ref['feature_ms'],
              members=members,simultaneous=True,seeds=[1])
    if new_seed is not None:
        assert sources==['a01n4600'] and new_seed in (2,3)
        members.append([name,'seed'+str(new_seed)])
        spec.update({k:cfg[k] for k in ('route','d','epochs','batch','lr','project_steps','threads')})
        spec.update(train_member=True,seeds=[new_seed],skip_fill=any(r.get('verdict')=='KEEP_SPEED' for r in history()))
        spec['group_gap_only']=any(r.get('verdict')=='KEEP_GROUP' for r in history())
        if new_seed==3:
            spec.update(hypothesis='Does the historical c6h fixed three-seed recipe improve A01pair enough to qualify as a separate second screen, with no incumbent vote?',
                        risk='layout bias may persist across three models even after the same simultaneous calibration',
                        fail='close pure A seed combinations. No subset selection and no adding further seeds.')
            spec['power'].update(expected=.0673,source='A01sim to A01pair gains .0050 on h5. Independent variance proportional to inverse seed count would predict one third of that as the final increment.')
    else:
        assert sources==['a01n4600','b01n4600']
    assert len(set(map(tuple,members)))==(3 if new_seed==3 else 2)
    return launch(spec,sorted(set(files)))


def with_incumbent():
    from hashlib import sha256
    a=RUNS/'a01pair'
    old=read(a/'config.json')
    ref=read(a/'card.json')
    assert old['simultaneous'] and len(old['members'])==2
    assert abs(ref['permutation_gain'])<=.002 and ref['estimated_ms']<=20
    cfg={k:old[k] for k in ['parts','members','feature_ms','standard_seconds','games','seeds','then','fail','success']}
    cfg.update(name='a01vote',kind='calibration',entry='calibrate_run.py',torch=True,minutes=10,
               stop=FENCE.isoformat(),frozen_grid='a01pair',incumbent=True,
               grid_hash=sha256((a/'calibration.json').read_bytes()).hexdigest(),
               hypothesis='One frozen HV3 vote beside two calibrated A votes reduces their common confidence error without another fit or weight search.',
               required='.035 nat both metrics, within .010 of leader, errors <=1.02, estimated <=20 ms',
               kill='any failure or abs(permutation)>.002. No other weights or recalibration.',
               risk='the errors may be shared with HV3 and mean loss may regress beyond the .010 limit',
               power=dict(n=400,sd=.05,effect=.035,expected=ref['vs']['b3-1']['piece']['gain']*8/9,kind='probe',
                          source='a01pair h5 gain times 1-(1/3)^2 assuming a locally quadratic loss minimized near the learned posterior. Convexity guarantees only 2/3.'))
    best=RUNS/history()[-1]['internal_best']
    files=model_files(cfg['members'])+[a/'calibration.json',best/'prediction.npy',best/'card.json']
    files.extend(BASE/'raw'/(s+'.json') for s in cfg['parts']+['h5'])
    return launch(cfg,sorted(set(files)))


if __name__=='__main__':
    if sys.argv[1:]==['pair']:
        sys.exit(bundle('a01pair',['a01n4600'],2))
    if sys.argv[1:]==['trio']:
        sys.exit(bundle('a01trio',['a01n4600'],3))
    if sys.argv[1:]==['ab']:
        sys.exit(bundle('ab01',['a01n4600','b01n4600']))
    if sys.argv[1:]==['vote']:
        sys.exit(with_incumbent())
    raise SystemExit('choose pair, trio, ab or vote')

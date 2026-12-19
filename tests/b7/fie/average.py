"""Evaluate a single weight-averaged training trajectory with locked calibration."""
import sys
from dispatch import BASE,FENCE,history,launch,read
from probe import SETS

RUNS=BASE/'runs'


def register(n):
    assert n in (1600,4600)
    prior=history()
    best=prior[-1]['internal_best']
    if n>1600:
        step=next(r for r in prior if r['event']=='result' and r['run']=='a04')
        assert step['verdict'] in ('PROBE_POSITIVE','H5_READY')
    name='a04' if n==1600 else 'a04n4600'
    cfg=read(RUNS/'a01/config.json')
    first=read(RUNS/'a01sim/config.json')
    lead=read(RUNS/best/'card.json')['vs']['b3-1']['piece']['gain']
    required=max(.018,lead-.01)
    expected=.05844 if n==1600 else step['value']['gain']+.01
    assert expected>=required
    source=('A01 .04362 + 20% of .05647 excess train/dev gap + .00353 from calibration. Stretch estimate, no h6 input.'
            if n==1600 else 'A04 smaller fit plus .01 from the previously measured nested data increase.')
    cfg.update(name=name,games=n,parts=SETS[n],entry='calibrate_run.py',kind='probe' if n==1600 else 'curve',
               stop=FENCE.isoformat(),minutes=15 if n==1600 else 40,average_final=True,
               members=[[name,'seed1']],seeds=[1],train_member=True,skip_fill=True,simultaneous=True,
               standard_seconds=first['standard_seconds'],feature_ms=first['feature_ms'],
               hypothesis='Fixed average of epochs 4 to 6 for one A01 training trajectory plus unchanged reserved-grid calibration reduces late-fit variance.',
               required=f'h5 gain >= {required:.6f} nat, both shuffled gains within .002, then fully qualified calibration before h6',
               power=dict(n=400,sd=.05,effect=required,expected=expected,source=source,kind='probe'),
               risk='weight averaging may preserve most layout errors or lose late training signal',
               kill='common loss floor or permutation failure. No averaging window search.',
               success='fit the full fixed data block' if n==1600 else 'consider h6 only if every h5 gate is green',
               fail='close the weight averaging route, retain the already frozen first candidate',
               then='run all micro-gates only on h6-qualified models')
    files=[RUNS/best/'card.json',RUNS/best/'prediction.npy']
    files.extend(BASE/'raw'/(s+'.json') for s in cfg['parts']+['cal','h5'])
    return launch(cfg,files)


if __name__=='__main__':
    sys.exit(register(int(sys.argv[1])))

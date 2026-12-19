"""Compose a single preregistered, fixed-sample B7 experiment. Never chain fits."""
from pathlib import Path
import sys

from dispatch import BASE,HERE,FENCE,history,launch,read

SETS={1200:['tr12'],1600:['tr12','tr04'],2800:['tr12','tr04','tr2'],
      3200:['tr12','tr04','tr2','tr3'],4600:['tr12','tr04','tr2','tr3','tr4']}

A=dict(name='a01',route='A',d=64,games=1600,seeds=[1],epochs=6,batch=128,lr=.0025,project_steps=12,
       hypothesis='A single relational attention layer over public piece histories and full-seat inventories gains at least .018 nat on h5 for candidate A.',
       source='c6h static joint 0.019 nat. Hypothesis: at 1600 games the added event and casualty context saves another ~0.005 nat; C6H joint reveal +.082 justifies headroom, not conversion.',
       expected=.024,risk='auxiliary dead tokens may dominate sparse live evidence; or sharp errors grow while average improves',
       success='evaluate fixed data sizes toward 4600 and calibrate once on reserved j0',
       fail='inspect one concrete implementation issue if present, otherwise switch to event route B',
       then='use h6 only for a frozen candidate with plausible .035 gains and confidence gate')


B=dict(A,name='b01',route='B',
       hypothesis='Can a stride-2 temporal convolution over event pairs and a gated bilinear interaction reach the viable interval within .010 nat of the h5 leader at 1600 games?',
       expected=.052,source='A measured .04362 at 1600; hypothesis: sharing filters over sparse histories recovers about one eighth of the gap from the average to the moved-piece gain (.128 at full size). Uncertain.',
       risk='pooling adjacent events may lose single attack evidence, or fit layout habits that do not transfer',
       success='fit B on all 4600 games as a potential fixed A+B partner, then apply the locked error constraint',
       fail='close B below the floor, unless a concrete implementation error explains it',
       then='consider the A seed ensemble with frozen calibration and independently fitted matched controls')


A2=dict(A,name='a02',route='A2',
        hypothesis='Can a dedicated direct-contact channel keep capture and exchange messages from being diluted by all 75 tokens?',
        expected=.056,source='h5 only: moved gain rises .065 to .142 from A01 to A01pair. Recovering that gap for the 14.4% moved subset plus .0013 from correlated inventory would yield .056 at 1600. Stretch hypothesis.',
        risk='the attention prior may already capture these contacts; most unmoved pieces have none',
        success='train this independently qualified alternative on 4600 and apply the fixed j0 rule',
        fail='discard the direct-contact arm, retain the already frozen selection',
        then='contrast the public layout and casualty attribution of a different A design, without consulting h6')


A3=dict(A,name='a03',route='A3',
        hypothesis='Will masking 15% of standardized public input coordinates during fitting reduce co-adaptation to training layouts at the same compute and sample size?',
        expected=.0577,source='A01 h5 gain .04362 and train/dev gap .07911 vs null gap .02264. Hypothesis: recover one quarter of that excess gap through training-only regularization.',
        risk='masking may destroy rare attack evidence or leave layout correlations intact',
        success='qualify the unchanged inference architecture for a separate 4600-game fit and locked calibration',
        fail='discard the training-only masking arm under the common floor; no dropout rate sweep',
        then='preserve the frozen original and pursue only independently justified A candidates')


def register(params):
    cfg=dict(params)
    rows=history()
    assert rows and rows[-1]['event']!='preregister'
    best=rows[-1]['internal_best']
    cfg.update(entry='iteration.py',torch=True,kind='probe' if cfg['games']==1600 else 'curve',
               parts=SETS[cfg['games']],threads=16,stop=FENCE.isoformat())
    runs=[r for r in rows if r['event']=='result' and r.get('card') and not r['verdict'].endswith('HALT')]
    if runs:
        cfg['standard_seconds']=runs[0]['value']['elapsed']
        cfg['skip_fill']=any(r['verdict']=='KEEP_SPEED' for r in runs)
        last=next(r for r in reversed(runs) if r['metric']=='h5 paired nll gain (nat)')['card']['vs']['internal_best']['piece']
        cfg['near_flat']=abs(last['gain'])<last['se']
    curve=cfg['kind']=='curve'
    cfg['minutes']=40 if curve else 15
    cfg.update(required='first probe +.018 nat; h6 +.035 by piece AND decision; time <=20ms; confident errors <=1.02x',
               kill='15 min probe or 40 min curve, permutation beyond .002 nat, nonfinite or support error; drop below .018, >.010 behind best or second consecutive <1 SE')
    # Development comparison targets baseline, with game as the independent unit.
    cfg['power']=dict(n=400,sd=cfg.pop('sd',.06),effect=.018,kind='probe',
                      expected=cfg.pop('expected'),source=cfg.pop('source'))
    raw=[BASE/'raw'/(n+'.json') for n in cfg['parts']+['h5']]
    assert all(read(f)['prefix'] and not read(f)['games_missing_third'] for f in raw)
    files=raw+[HERE/'build.py']
    if best!='b3-1':
        files+=[BASE/'runs'/best/f for f in ['prediction.npy','card.json']]
    return launch(cfg,files)


if __name__=='__main__':
    if sys.argv[1:]==['a01']:
        sys.exit(register(A))
    if sys.argv[1:]==['b01']:
        sys.exit(register(B))
    if sys.argv[1:]==['a02']:
        sys.exit(register(A2))
    if sys.argv[1:]==['a03']:
        sys.exit(register(A3))
    raise SystemExit('select a registered candidate')

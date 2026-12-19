"""Nested, fixed learning curve for a surviving B7 candidate. No sample extension of an existing fit."""
import json
import math
from pathlib import Path
import sys

from dispatch import BASE,FENCE,history,launch,native_files,read
from probe import register,SETS

SIZES=(1200,1600,2800,4600)
TAIL=[['tr2','j0',11400,12600],['tr3','j0',12600,13000],['tr4','j0',13000,14400]]


def registered(name):
    prior=[x for x in history() if x['event']=='result' and x['run']==name]
    assert len(prior)==1 and prior[0]['verdict'] in ('PROBE_POSITIVE','H5_READY','PLATEAU','ROUTE_BELOW_FLOOR')
    folder=BASE/'runs'/name
    return read(folder/'config.json'),prior[0]


def export_tail(probe):
    cfg,record=registered(probe)
    assert cfg['games']==1600 and record['value']['gain']>=.018
    # Check all completion receipts, not just the existence of a directory.
    receipts=[BASE.parent/'panel'/f'b0-{i}.jsonl.run.json' for i in (11000,11850,12700,13550)]
    assert all(read(p)['status']=='done' and read(p)['lines']==850 for p in receipts)
    for _,group,a,b in TAIL:
        assert all((BASE.parents[1]/'data/derived/hv2'/group/f'g-1-{j}.bin').is_file() for j in range(a,b))
    tag='raw01'
    conf=dict(name='tail',kind='raw',entry='export.py',tag=tag,build=False,parts=TAIL,
              minutes=12,stop=FENCE.isoformat(),
              hypothesis=f'Complete the fixed learning curve for {probe} with only unseen j0 trajectories and the original exporter.',
              power=dict(n=3000,sd=0.,effect=1.,expected=1.,kind='probe',source='exact completeness of prior controller-generated batches, no efficacy inference'),
              required='Every new file, identity support and causal prefix must match. No h5 or calibration games.',
              risk='concurrent controller batch might be incomplete',
              kill='any duplicate or missing game, phase or checksum failure',success='fit remaining preregistered curve sizes',
              fail='preserve evidence and do not downsize a panel')
    return launch(conf,native_files()+receipts+[BASE/(tag+'.exe'),BASE/(tag+'.build.json')])


def point(probe,n):
    cfg,r=registered(probe)
    assert cfg['games']==1600 and r['value']['gain']>=.018 and n in (1200,2800,4600)
    allowed=('route','d','seeds','epochs','batch','lr','project_steps','recipe')
    param={k:cfg[k] for k in allowed if k in cfg}
    # The 1200-game fit is a nested estimate, not a competing model selected for play.
    anticipated=r['value']['gain']+.01*math.log2(n/1600)
    source=f"{probe} measured {r['value']['gain']:.6f} nat at 1600 games. HV3 prior ~.01 nat per doubling. Extrapolation only."
    param.update(name=f'{probe}n{n}',games=n,curve_of=probe,expected=anticipated,
        sd=r['SE']*20,source=source,
        hypothesis=f'What h5 gain does frozen {probe} reach at the independently fixed {n} training games?',
        risk='nested training rows may add little after the opening and public-action evidence saturate',
        success='finish the predeclared size grid, then calibrate on j0 9400-9799 only',
        fail='record the learning curve and re-evaluate the capacity case before proceeding',
        then='select route B if the calibrated A model plateaus under the gate')
    return register(param)


def fit_limit(pairs):
    # g(n) = limit - c (n/1200)^(-alpha). Report exponent-bound hits explicitly.
    assert len(pairs)>=3 and len(set(n for n,_ in pairs))==len(pairs)
    y=[g for _,g in pairs]
    ymean=sum(y)/len(y)
    fits=[]
    for k in range(10,401):
        alpha=k/200
        x=[(n/1200)**(-alpha) for n,g in pairs]
        mean=sum(x)/len(x)
        c=max(0.,-sum((a-mean)*(b-ymean) for a,b in zip(x,y))/sum((a-mean)**2 for a in x))
        limit=ymean+c*mean
        sse=sum((limit-c*a-b)**2 for a,b in zip(x,y))
        fits.append((sse,alpha,limit,c))
    sse,alpha,limit,c=min(fits)
    return dict(limit=limit,alpha=alpha,amplitude=c,rmse=math.sqrt(sse/len(y)),boundary=alpha in (.05,2.),
                limits_at_bounds=[fits[0][2],fits[-1][2]])


def curve(probe):
    rows=[]
    for n in SIZES:
        name=probe if n==1600 else f'{probe}n{n}'
        cfg,r=registered(name)
        assert cfg['parts']==SETS[n] and (n==1600 or cfg['curve_of']==probe)
        rows.append(dict(games=n,piece=r['value']['gain'],decision=r['value']['decision'],
                         se=r['SE'],seconds=60*r['minutes'],errors=r['value']['confident_errors']))
    out=dict(rows=rows,calibration_games_excluded=400,fit_games_compared=[2800,4600],
             total_bank_sizes=[3200,5000])
    for unit in ('piece','decision'):
        out[unit]=fit_limit([(row['games'],row[unit]) for row in rows])
        out[unit]['delta_2800_to_4600_fit']=rows[-1][unit]-rows[-2][unit]
    out['expansion_eligible']=all(out[k]['delta_2800_to_4600_fit']>=.008 and out[k]['limit']>=.04
                                  for k in ('piece','decision'))
    return out


if __name__=='__main__':
    op,name=sys.argv[1:3]
    if op=='export':
        sys.exit(export_tail(name))
    if op=='point':
        sys.exit(point(name,int(sys.argv[3])))
    if op=='report':
        print(json.dumps(curve(name),allow_nan=False))
    else:
        raise SystemExit('export | point | report')

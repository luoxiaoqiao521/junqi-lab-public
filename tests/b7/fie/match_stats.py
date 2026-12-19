"""Predeclared unit of analysis: a whole swapped pair. No in-wave feedback."""
import math
from statistics import mean,stdev
import numpy as np

LOOKS={150:(2.91,.50),300:(2.06,.515),450:(1.68,None)}
SD=.32071


def score_units(result,swap):
    assert result in (1,2,3,4) and swap in (0,1)
    return 1 if result>=3 else 2*int(result==1+swap)


def validate(rows,split,start,pairs,opponent):
    assert len(rows)==pairs*2
    for i,r in enumerate(rows):
        key=(r['split'],r['pair'],r['swap'],r['opponent'])
        assert key==(split,start+i//2,i%2,opponent)
        assert r['fallbacks']==0 and r['units']==score_units(r['result'],r['swap'])
        assert r['a'][0]+r['b'][0]==r['plies']
        assert all(v>0 and math.isfinite(v) for k in ('a','b') for v in r[k])
        assert math.isfinite(r['trace_ms']) and r['trace_ms']>=0
        assert r['first_out_a'] in (-1,0,1)


def timing(rows):
    z=np.array([[*r['a'],*r['b'],r['trace_ms']] for r in rows],dtype=float)
    def measures(a):
        ma,ta,na,mb,tb,nb,extra=np.moveaxis(a,-1,0)
        return ta/ma,tb/mb,na/ma,nb/mb,(ta+extra)/ma
    ma,mb,na,nb,total=measures(z.sum(0))
    # Paired, delete-one-deal jackknife for the ratio including bookkeeping.
    leave=z.sum(0)-z.reshape(-1,2,7).sum(1)
    x,y,_,_,both=measures(leave)
    n=len(leave)
    se=lambda ratio:float(ratio.std(ddof=0)*math.sqrt(n-1))
    return dict(a_ms=float(ma),b_ms=float(mb),a_nodes=float(na),b_nodes=float(nb),moves_a=int(z[:,0].sum()),
                moves_b=int(z[:,3].sum()),ratio=float(ma/mb),ratio_se=se(x/y),a_with_trace_ms=float(total),
                inclusive_ratio=float(total/mb),inclusive_se=se(both/y),fallbacks=sum(r['fallbacks'] for r in rows))


def pair_ci(units):
    # The empirical bootstrap is multinomial on the five possible pair scores.
    freq=np.bincount(units,minlength=5)/len(units)
    rng=np.random.default_rng(93480121)
    sample=rng.multinomial(len(units),freq,size=50000)@np.arange(5)/(4*len(units))
    return np.quantile(sample,[.025,.975]).tolist()


def performance(rows):
    units=[a['units']+b['units'] for a,b in zip(rows[::2],rows[1::2],strict=True)]
    p=mean(units)/4
    se=stdev(units)/(4*math.sqrt(len(units)))
    assert 0<p<1 and se>0
    wdl=[sum(r['units']==u for r in rows) for u in [2,1,0]]
    truncated=sum(r['result']==4 for r in rows)
    return dict(pairs=len(units),games=len(rows),score=p,se=se,ci=pair_ci(units),z=(p-.5)/se,
                elo=400*math.log10(p/(1-p)),wdl=wdl,truncated=truncated,
                pessimistic=p-.5*truncated/len(rows),pair_units=[units.count(i) for i in range(5)],
                target=p>=.53,aim=p>=.58,mean_plies=mean(r['plies'] for r in rows))


def outcome(kind,v):
    if kind=='timing':
        return 'TIMING_PASS' if v['inclusive_ratio']<=1.20 and not v['fallbacks'] else 'TIMING_BLOCKED'
    if kind=='screen':
        critical,lower=LOOKS[v['pairs']]
        if v['z']>=critical:
            return 'SCREEN_CROSSED'
        if lower is not None and v['score']<lower:
            return 'SCREEN_FUTILE'
        return 'SCREEN_FINAL' if lower is None else 'CONTINUE'
    if kind=='confirm':
        assert v['pairs']==450
        return 'CONFIRM_PASS' if v['score']>=.53 and v['z']>=1.644854 else 'CONFIRM_BELOW'
    assert kind=='anchor' and v['pairs']==150
    return 'ANCHOR_PASS' if v['score']>=.549-2*v['se'] else 'HV3_SPECIFIC'

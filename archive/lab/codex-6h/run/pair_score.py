"""Fixed paired screen, per-deal uncertainty and the existing HV4 shrinkage rule."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import statistics as stats
import subprocess
import sys

REGISTRY = '4cce0c49324e01236bac55a779b50fcbf2505c19:tests/hv4/screens.json'


def spread():
    data = subprocess.check_output(['git','show',REGISTRY])
    history = json.loads(data)['screens']
    variance = stats.variance(x['score'] for x in history)
    sampling = stats.mean(x['score']*(1-x['score'])/x['games'] for x in history)
    return max(0., variance-sampling), hashlib.sha256(data).hexdigest()


def verdict(score, se, shrunk):
    if score < .5-se:
        return 'negative'
    if shrunk >= .53 or score >= .55:
        return 'confirm'
    return 'no_confirmation'


def summary(rows, start, n, tau2):
    assert len(rows)==2*n
    expected = {(i,s) for i in range(start,start+n) for s in [0,1]}
    assert {(r['pair'],r['swap']) for r in rows}==expected
    totals = Counter()
    scores = Counter()
    affected = Counter()
    for r in rows:
        res = r['result']
        assert res in (1,2,3,4)
        units = 1 if res==3 else 2*int(res==1+r['swap'])
        assert units==r['units']
        scores[r['pair']]+=units/4
        if res==4:
            totals['trunc']+=1
        else:
            totals[['loss','draw','win'][units]]+=1
        for k in ('a','b'):
            m,t,b = r[k]
            assert m>=0 and b>=0 and math.isfinite(t) and t>=0
            totals[k+'_moves']+=m
            totals[k+'_ms']+=t
            totals[k+'_nodes']+=b
        first = r['first_out_a']
        if first in (0,1):
            affected[f'first_out_a_{first}']+=1
            affected[f'units_first_out_a_{first}']+=units
    vals = list(scores.values())
    sd = stats.stdev(vals)
    score = stats.mean(vals)
    se = sd/math.sqrt(n)
    k = tau2/(tau2+se*se) if tau2+se*se else 0.
    shrunk = .5+(score-.5)*k
    sides = {k:dict(ms_per_move=totals[k+'_ms']/totals[k+'_moves'],
                    moves=totals[k+'_moves'],nodes_per_move=totals[k+'_nodes']/totals[k+'_moves']) for k in ('a','b')}
    return dict(pairs=n,games=len(rows),start=start,end=start+n-1,score=score,se=se,sd=sd,
                ci95=[score-1.96*se,score+1.96*se],trunc_upper=score+totals['trunc']/len(rows),
                w_d_l_t=[totals[k] for k in ('win','draw','loss','trunc')],tau2=tau2,shrunk=shrunk,
                two_se=2*se,n_for_05=math.ceil((2*sd/.05)**2),n_for_03=math.ceil((2*sd/.03)**2),
                first_elimination=dict(affected),sides=sides,verdict=verdict(score,se,shrunk),
                score_by_swap=[stats.mean(r['units']/2 for r in rows if r['swap']==s) for s in (0,1)])


if __name__=='__main__':
    path, start, n = sys.argv[1:]
    tau2, digest = spread()
    out = summary([json.loads(x) for x in Path(path).read_text().splitlines()],int(start),int(n),tau2)
    print(json.dumps(dict(out, registry=digest),allow_nan=False))

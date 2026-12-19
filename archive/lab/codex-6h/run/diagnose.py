"""D10 diagnosis. Always compare a complete, ordered panel; all statistics are game-clustered."""
from pathlib import Path
from itertools import product
import json
import math
import sys
import numpy as np

ARMS = ('0','1','2','3','4','5','6','ru')
COST = ('3','5','4','6','2','1','0')
SEED = 93480121


def paired(x, groups):
    x = np.asarray(x, float)
    n = np.bincount(groups)
    assert len(x)==len(groups) and (n>0).all() and np.isfinite(x).all()
    avg = x.mean()
    sd = float(((np.bincount(groups,x)-avg*n)/n.mean()).std(ddof=1))
    se = sd/math.sqrt(len(n))
    return dict(value=float(avg),sd=sd,se=se,two_se=2*se,
                need02=math.ceil((2*sd/.02)**2),need04=math.ceil((2*sd/.04)**2))


def choose(gains, groups):
    ranking = sorted(COST,key=lambda k:-float(gains[k].mean()))
    top,second = ranking[:2]
    gap = paired(gains[top]-gains[second],groups)
    best = float(gains[top].mean())
    selected = None
    if best < .02:
        branch = 'below_02'
    elif best>=.04 and gap['value']>0 and gap['value']>=gap['se']:
        selected,branch = top,'clear'
    else:
        selected = next((k for k in COST if gains[k].mean()>.03),None)
        branch = 'close' if selected else 'no_cheap_arm'
    return dict(ranking=ranking, gap=gap, branch=branch, selected=selected)


def bounded_choice(gains, shocks, selected):
    """Sufficient certificates only. Sum half-point changes before dividing."""
    n=len(next(iter(gains.values())))
    radius={k:0. for k in COST}
    for shock in shocks:
        for k,effect in shock.items():
            radius[k]+=abs(float(effect.sum()))/2
    hi={k:(float(x.sum())+radius[k])/n for k,x in gains.items()}
    if selected is None:
        return max(hi.values())<=.03
    lo=(float(gains[selected].sum())-radius[selected])/n
    # The same class must win the cheap fallback and any clear-leader route.
    return (lo>.03 and all(hi[k]<=.03 for k in COST[:COST.index(selected)])
            and all(k==selected or hi[k]<.04 or hi[k]<lo for k in COST))


def resolve(gains, groups, base, movers, data):
    """A truncated result is unknown. Use a midpoint for display only.

    Check every win/draw/loss completion before routing. The same recorded
    game's result is shared by its decisions, and the same runner by all arms.
    """
    result=choose(gains,groups)
    shocks=[]
    ru,rch,_=data['ru']
    for g in np.unique(groups[base==4]):
        # One game result, with opposite score changes for the two teams.
        rows=(groups==g)*np.where(movers%2==0,1,-1)
        effects={k:rows*(rch-data[k][1]) for k in COST}
        if any(x.any() for x in effects.values()):
            shocks.append(effects)
    for k,(res,ch,_) in data.items():
        for i in np.flatnonzero((res==4)&(ch==1)):
            effect=np.zeros(len(groups))
            effect[i]=-1 if k=='ru' else 1
            shocks.append({j:effect for j in COST} if k=='ru' else {k:effect})
    result.update(unresolved=len(shocks),completions_checked=0)
    if not shocks:
        return result
    # At most 59,049 combinations. For more unknowns, require a proof for
    # all completions by bounds alone, or explicitly withhold selection.
    if len(shocks)>10:
        if bounded_choice(gains,shocks,result['selected']):
            result.update(proof='bounds')
        else:
            result.update(midpoint_selection=result['selected'],selected=None,branch='censored',proof='limit')
        return result
    # One counterexample suffices to withhold a selection.
    for draws in product((-.5,.5,0.),repeat=len(shocks)):
        trial={k:x.copy() for k,x in gains.items()}
        for v,changes in zip(draws,shocks):
            for k,delta in changes.items():
                trial[k]+=v*delta
        result['completions_checked']+=1
        if choose(trial,groups)['selected']!=result['selected']:
            result.update(midpoint_selection=result['selected'],selected=None,branch='censored')
            break
    return result


def intervals(matrix, groups, draws=50000):
    # Ratio of sums over resampled games (100 of the 400 games have two decisions).
    rng = np.random.default_rng(SEED)
    n = np.bincount(groups)
    sums = np.stack([np.bincount(groups,x) for x in matrix])
    samples = []
    for start in range(0, draws, 500):
        ids = rng.integers(len(n),size=(min(500,draws-start),len(n)),dtype=np.int32)
        samples.append(sums[:,ids].sum(axis=2)/n[ids].sum(axis=1))
    boot = np.concatenate(samples,axis=1)
    return np.quantile(boot,[.025,.975],axis=1).T.tolist()


def read(path):
    return [json.loads(x) for x in path.read_text().splitlines()]


def panel(root, overrides=None):
    records = read(root/'h4.jsonl')
    index = {r['index']:r for r in records}
    assert len(records)==len(index)==400 and sorted(index)==list(range(2000,2400))
    cases = [(d,int(i),int(t)) for d,i,t in (x.split() for x in (root/'cases.txt').read_text().splitlines())]
    assert len(cases)==len(set(cases))==500 and all(d=='h4' and 0<=t<index[i]['plies'] for d,i,t in cases)
    groups = np.array([i-2000 for _,i,_ in cases])
    assert np.array_equal(np.sort(np.bincount(groups)), np.repeat([1,2],[300,100]))
    base = np.array([index[i]['result'] for _,i,_ in cases])
    assert np.isin(base,[1,2,3,4]).all()
    movers = None
    data = {}
    for k in (*ARMS,'aa'):
        rows = read((overrides or {}).get(k,root/(k+'.jsonl')))
        expected = 32 if k=='aa' else 500
        assert len(rows)==expected and [(r['dir'],r['index'],r['ply']) for r in rows]==cases[:expected]
        v = np.array([r['mover'] for r in rows])
        if movers is None:
            movers=v
        assert np.isin(v,[0,1,2,3]).all() and np.array_equal(v,movers[:expected])
        res = np.array([r['result'] for r in rows])
        ch = np.array([r['changed'] for r in rows])
        follow = np.array([r['follow'] for r in rows])
        assert np.isin(res,[1,2,3,4]).all() and np.isin(ch,[0,1]).all()
        assert np.all((ch==1)|(base[:expected]==res))
        assert np.all((follow>=0)&(follow<=4*ch)) and (k not in ('ru','aa') or not follow.any())
        if k=='aa':
            assert not ch.any() and all(r['continuation']>0 for r in rows)
        else:
            assert all(bool(r['continuation'])==bool(r['changed']) for r in rows)
            data[k]=(res,ch,follow)
    assert data['0'][1].sum()>0, 'joint truth positive control never changed a decision'
    return groups,base,movers,data


def score(result, mover):
    # Draw = 1/2. Truncations carry an interval [0,1] for descriptive scoring only.
    return np.where(result>=3,.5,(result==1+mover%2).astype(float))


def report(groups, base, movers, data, draws=50000):
    baseline=score(base,movers)
    z = {k:ch*(score(r,movers)-baseline) for k,(r,ch,_) in data.items()}
    gains = {k:z[k]-z['ru'] for k in COST}
    decision = resolve(gains,groups,base,movers,data)
    superadd = z['0']-z['1']-z['2']
    top,second = decision['ranking'][:2]
    matrix = [z[k] for k in ARMS]+[gains[k] for k in COST]+[superadd,gains[top]-gains[second]]
    ci = intervals(matrix,groups,draws)
    summary = {}
    ru,rch,_=data['ru']
    for j,k in enumerate(ARMS):
        r,ch,follow=data[k]
        summary[k]=dict(changed=int(ch.sum()),change=float(ch.mean()),delta=paired(z[k],groups),
                        ci_delta=ci[j],truncated=int((r==4).sum()),follow=int(follow.sum()),
                        five_moves=int((follow==4).sum()),wins=int((z[k]>0).sum()),losses=int((z[k]<0).sum()))
        if k=='ru':
            continue
        # An unchanged arm shares the same censored outcome as the recorded game.
        width = .5*(ch*(r==4)+rch*(ru==4)+np.abs(rch-ch)*(base==4))
        summary[k].update(over_ru=paired(gains[k],groups),ci_over_ru=ci[len(ARMS)+COST.index(k)],
                          censored=[float(np.mean(gains[k]-width)),float(np.mean(gains[k]+width))],
                          ru_only_on_changes=paired(ch*gains[k],groups))
    decision['ci_gap']=ci[-1]
    return dict(cases=len(groups),games=len(np.unique(groups)),aa=32,bootstrap=draws,seed=SEED,
                baseline_truncated=int(np.sum(base==4)),arms=summary,superadd=paired(superadd,groups),
                ci_superadd=ci[-2],decision=decision)


if __name__=='__main__':
    root=Path(sys.argv[1])
    output=report(*panel(root))
    err=(root/'6.jsonl.err').read_text()
    assert all(x=='VOI restore seat' for x in err.splitlines()), 'unexpected diagnostic warning'
    output['mask6_seat_restores']=len(err.splitlines())
    print(json.dumps(output,allow_nan=False))

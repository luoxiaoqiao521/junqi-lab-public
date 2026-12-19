"""Recompute unconditional scores with integer half-points. Emit no positions or identities."""
from collections import defaultdict
from pathlib import Path
from statistics import mean,stdev
from math import isclose,sqrt
import json

ROOT = Path('build/c6h/belief')


def lines(name):
    return [json.loads(s) for s in (ROOT/(name+'.jsonl')).read_bytes().splitlines()]


def units(result,seat):
    assert result in (1,2,3,4)
    return 1 if result in (3,4) else 2*int((result-1)==seat%2)


def check(effect,groups,reported):
    average=mean(effect)/2
    totals=defaultdict(float)
    for group,value in zip(groups,effect,strict=True):
        totals[group]+=value/2-average
    se=stdev(totals.values())*sqrt(len(totals))/len(effect)
    assert isclose(average,reported['value'],abs_tol=1e-12)
    assert isclose(se,reported['se'],abs_tol=1e-12)


def main():
    r=json.loads((ROOT/'report.json').read_bytes())
    base={x['index']:x['result'] for x in lines('h4')}
    panel=[(int(i),int(t)) for _,i,t in (x.split() for x in (ROOT/'cases.txt').read_text().splitlines())]
    groups=[i for i,_ in panel]
    assert len(set(panel))==len(panel)==500 and len(set(groups))==len(base)==400
    runner=lines('ru')
    deltas={}
    for k in ('ru',*'0123456'):
        rows=lines('closed-'+k if k in r.get('matched',{}) else k)
        assert [(x['index'],x['ply']) for x in rows]==panel
        raw=[]
        for x,b in zip(rows,runner,strict=True):
            v=x['mover']
            assert v==b['mover']
            d=units(x['result'],v)-units(base[x['index']],v)
            assert x['changed'] or d==0
            raw.append(d)
        deltas[k]=raw
        arm=r['arms'][k]
        assert sum(x['changed'] for x in rows)==arm['changed']
        check(raw,groups,arm['delta'])
        if k!='ru':
            paired=[x-y for x,y in zip(raw,deltas['ru'],strict=True)]
            check(paired,groups,arm['over_ru'])
            check([a*x['changed'] for a,x in zip(paired,rows,strict=True)],groups,arm['ru_only_on_changes'])
    interaction=[a-b-c for a,b,c in zip(*(deltas[k] for k in '012'),strict=True)]
    check(interaction,groups,r['superadd'])
    a,b=r['decision']['ranking'][:2]
    check([x-y for x,y in zip(deltas[a],deltas[b],strict=True)],groups,r['decision']['gap'])
    focus=r['decision']['selected'] or a
    # First non-censored positive, negative and unchanged example in fixed panel order.
    samples={}
    for j,x in enumerate(lines(focus)):
        if 4 in (x['result'],base[x['index']],runner[j]['result']):
            continue
        d=deltas[focus][j]
        key='improved' if d>0 else 'worse' if d<0 else 'same_move' if not x['changed'] else None
        if key and key not in samples:
            samples[key]=dict(deal=x['index'],ply=x['ply'],gain=d/2,runner_gain=deltas['ru'][j]/2)
    print(json.dumps(dict(arms=len(deltas),decisions=len(panel),paired_estimates_and_SE=True,
                          focus=focus,examples=samples)))


if __name__=='__main__':
    main()

"""Recompute the frozen slice gate and paired screen from aggregate-only rows."""
from collections import Counter,defaultdict
from math import ceil,isclose,sqrt
from pathlib import Path
from statistics import mean,stdev
import json

ROOT=Path('build/c6h')


def read(path):
    return [json.loads(x) for x in (ROOT/path).read_bytes().splitlines()]


def same(a,b):
    assert isclose(a,b,rel_tol=1e-10,abs_tol=1e-12),(a,b)


def offline():
    rows=read('joint/scores.jsonl')
    ids=read('belief/0.jsonl')
    gate,=read('joint/gate.json')
    assert len(rows)==len(ids)==500
    for a,b in zip(rows,ids,strict=True):
        assert (a['index'],a['ply'],a['mover'])==(b['index'],b['ply'],b['mover'])
    for field,flipped in [('changed',1),('unchanged',0),('all',None)]:
        z=gate[field]
        clubs=defaultdict(lambda:[0.,0.])
        total=empty=0
        for row,tag in zip(rows,ids,strict=True):
            if flipped is not None and tag['changed']!=flipped:
                continue
            n=sum(row['n'])
            if n==0:
                empty+=1
                continue
            club=clubs[row['index']]
            club[0]+=sum(row['base'])
            club[1]+=sum(row['net'])
            total+=n
        ref,cand=zip(*clubs.values())
        assert z['rows']==total and z['empty']==empty and len(clubs)==z['games']
        same(sum(ref)/total,z['baseline'])
        same(sum(cand)/total,z['candidate'])
        ratio=sum(cand)/sum(ref)
        same(ratio-1,z['rel'])
        spread=stdev(y-ratio*x for x,y in zip(ref,cand,strict=True))*sqrt(len(clubs))/sum(ref)
        same(spread,z['se_rel'])
    assert gate['gate']==(gate['changed']['candidate']<gate['changed']['baseline'] and
                          gate['unchanged']['candidate']<=1.005*gate['unchanged']['baseline'])
    return gate['gate']


def pairs(rows,summary):
    assert len(rows)==400
    actual={(r['pair'],r['swap']):r for r in rows}
    assert set(actual)=={(i,j) for i in range(3250,3450) for j in (0,1)}
    values=[]
    counters=Counter()
    side=defaultdict(float)
    for i in range(3250,3450):
        points=0.
        for j in (0,1):
            r=actual[i,j]
            result=r['result']
            assert result in (1,2,3,4)
            first=r['first_out_a']
            assert first in (-1,0,1) and (first==-1)==(r['first_out_ply']==-1)
            label='D' if result==3 else 'T' if result==4 else 'W' if result==j+1 else 'L'
            counters[label]+=1
            pts={'W':1.,'D':.5,'T':0.,'L':0.}[label]
            assert pts*2==r['units']
            points+=pts
            for k in 'ab':
                for m,x in zip(('moves','ms','nodes'),r[k],strict=True):
                    side[k+m]+=x
        values.append(points/2)
    assert summary['w_d_l_t']==[counters[k] for k in 'WDLT']
    same(mean(values),summary['score'])
    same(stdev(values)/sqrt(200),summary['se'])
    for k in 'ab':
        same(side[k+'ms']/side[k+'moves'],summary['sides'][k]['ms_per_move'])
        same(side[k+'nodes']/side[k+'moves'],summary['sides'][k]['nodes_per_move'])
    bins=Counter(int(v*4) for v in values)
    return dict(pair_histogram=[bins[i] for i in range(5)],need06=ceil((2*stdev(values)/.06)**2),
                relative_ms=summary['sides']['a']['ms_per_move']/summary['sides']['b']['ms_per_move']-1)


if __name__=='__main__':
    result=dict(offline=offline())
    if (ROOT/'joint-screen.json').exists():
        screen,=read('joint-screen.json')
        result.update(pairs(read('joint-screen.jsonl'),screen))
    print(json.dumps(result))

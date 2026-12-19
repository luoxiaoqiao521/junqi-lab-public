"""Fast synthetic sentinels: no decisions or outcomes from the lab are read."""
import json
import math
import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import attribution_check as audit
import joint_check
import diagnose as d
from leaf_eval import gate, COLS, N
from pair_score import summary, verdict, spread
from sample import sample


def rejected(action):
    try:
        action()
    except AssertionError:
        return
    raise AssertionError('corrupted panel accepted')


def match():
    rows=[]
    for j,res in enumerate([1,2,3,1,4,2]):
        s=j%2
        rows.append(dict(pair=10+j//2,swap=s,result=res,units=1 if res==3 else 2*int(res==s+1),
                         a=[1,2,3],b=[1,1,2],first_out_a=-1))
    x=summary(rows,10,3,0)
    assert x['score']==3.5/6 and x['shrunk']==.5 and x['w_d_l_t']==[3,1,1,1]
    assert math.isclose(x['se'], np.std([1,.25,.5], ddof=1)/np.sqrt(3))
    assert math.isclose(x['trunc_upper'],4.5/6)
    assert verdict(.48,.01,.5)=='negative' and verdict(.54,.02,.52)=='no_confirmation'
    assert verdict(.55,.02,.5)=='confirm' and verdict(.54,.02,.53)=='confirm'
    rejected(lambda:summary(rows[:-1]+rows[:1],10,3,0))
    assert spread()[0]>=0
    fixed=[dict(rows[i%6],pair=3250+i//2,first_out_ply=-1) for i in range(400)]
    gate=summary(fixed,3250,200,0)
    result=joint_check.pairs(fixed,gate)
    assert sum(result['pair_histogram'])==200 and result['need06']>0
    rejected(lambda:joint_check.pairs(fixed[:-1]+fixed[:1],gate))
    rejected(lambda:joint_check.pairs(fixed,dict(gate,se=gate['se']+.001)))


def leaves():
    # The hand score points away from the label only on non-root rows.
    model=[np.zeros(s) for s in [(3,N,16),(3,16),(3,16,16),(3,16),(3,16),(3,)]]
    rows=np.zeros((24,COLS))
    rows[:,0]=np.repeat(np.arange(2400,2412),2)
    rows[:,2]=np.tile([10,10,80,80,170,170],4)
    rows[:,5]=np.tile([100,-100],12)
    rows[:,7]=np.tile([0,1],12)
    info=gate(rows,model,np.ones(3),np.zeros(3))
    assert info['gate'] and info['games']==12 and info['root_rel']>0 and info['rel']<0
    rows[:,5]*=-1
    assert not gate(rows,model,np.ones(3),np.zeros(3))['gate']


def fixtures(root):
    records=[dict(index=i,plies=16,result=2) for i in range(2000,2400)]
    cases=sample(records)
    assert cases==sample([dict(r,result=1) for r in records[::-1]])
    (root/'cases.txt').write_text(''.join(f'h4 {i} {t}\n' for i,t in cases))
    (root/'h4.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
    for k in (*d.ARMS,'aa'):
        lines=[]
        for j,(i,t) in enumerate(cases[:32 if k=='aa' else 500]):
            changed=int(j<{'0':100,'1':12,'2':40,'ru':5}.get(k,0))
            row=dict(dir='h4',index=i,ply=t,mover=0,changed=changed,result=2-changed,
                     continuation=int(k=='aa' or changed),follow=0)
            lines.append(json.dumps(row)+'\n')
        (root/(k+'.jsonl')).write_text(''.join(lines))


def masks(root):
    fixtures(root)
    args=d.panel(root)
    out=d.report(*args,draws=200)
    with redirect_stdout(io.StringIO()) as text:
        audit.ROOT=root
        (root/'report.json').write_text(json.dumps(out))
        audit.main()
    assert json.loads(text.getvalue())['paired_estimates_and_SE']
    rejected(lambda:audit.check([1,0],[0,1],dict(value=.25,se=0)))
    assert out['decision']['selected']=='0' and out['arms']['0']['over_ru']['value']==.19
    assert out['decision']['unresolved']==0
    assert out['arms']['2']['delta']['value']==.08 and out['arms']['3']['delta']['value']==0
    assert out['arms']['3']['over_ru']['value']==-.01 and out['arms']['3']['ru_only_on_changes']['value']==0
    assert math.isclose(out['superadd']['value'],.096)
    # One censored continuation toggles the strict +.03 threshold.
    groups,baseline,movers,obs=args
    tiny={k:(baseline.copy(),np.zeros(500,dtype=int),np.zeros(500,dtype=int)) for k in d.ARMS}
    tiny['0'][0][:15]=1
    tiny['0'][0][15]=4
    tiny['0'][1][:16]=1
    fragile=d.report(groups,baseline,movers,tiny,draws=30)
    assert fragile['decision']['selected'] is None and fragile['decision']['branch']=='censored'
    assert fragile['decision']['unresolved']==1
    tiny['0'][0][:14]=1
    tiny['0'][0][16:64]=1
    tiny['0'][1][16:64]=1
    assert d.report(groups,baseline,movers,tiny,draws=30)['decision']['selected']=='0'
    # The two movers in a single censored game may be on opposite teams.
    # A win for one is a loss for the other. Their missing base scores sum to 1.
    sides=np.zeros(500,dtype=int)
    sides[1]=1
    censored=np.full(500,2)
    censored[:2]=4
    test={k:(censored.copy(),np.zeros(500,dtype=int),np.zeros(500,dtype=int)) for k in d.ARMS}
    test['0'][0][:2]=3
    test['0'][0][2:17]=1
    test['0'][1][:17]=1
    stable=d.report(np.maximum(0,np.arange(500)-1),censored,sides,test,draws=30)['decision']
    assert stable['branch']=='no_cheap_arm' and stable['completions_checked']==3,stable
    # Many unknown continuations should never require an exponential search.
    large={k:(baseline.copy(),np.zeros(500,dtype=int),np.zeros(500,dtype=int)) for k in d.ARMS}
    large['0'][0][:13]=4
    large['0'][0][13:23]=1
    large['0'][1][:23]=1
    blocked=d.report(groups,baseline,movers,large,draws=30)['decision']
    assert blocked['branch']=='censored' and blocked['completions_checked']==0
    assert blocked['unresolved']==13 and blocked['selected'] is None
    large['0'][0][13:23]=2
    stable=d.report(groups,baseline,movers,large,draws=30)['decision']
    assert stable['proof']=='bounds' and stable['selected'] is None
    large['0'][0][13:63]=1
    large['0'][1][:63]=1
    stable=d.report(groups,baseline,movers,large,draws=30)['decision']
    assert stable['proof']=='bounds' and stable['selected']=='0'
    g=args[0]
    x={k:np.zeros(len(g)) for k in d.COST}
    assert d.choose(x,g)['branch']=='below_02'
    x['4'][:15]=1
    assert d.choose(x,g)['branch']=='no_cheap_arm'
    x['4'][15:19]=1
    x['3'][:18]=1
    assert d.choose(x,g)['selected']=='3'
    x['2'][:20]=1
    x['3'][:20]=1
    assert d.choose(x,g)['selected']=='3'
    assert math.isclose(d.paired(np.array([1.,1.,0.,0.]),np.array([0,0,1,1]))['se'],.5)
    path=root/'5.jsonl'
    saved=path.read_text().splitlines()
    path.write_text('\n'.join(saved[::-1]))
    rejected(lambda:d.panel(root))
    path.write_text('\n'.join(saved[:-1]+saved[:1]))
    rejected(lambda:d.panel(root))
    path.write_text('\n'.join(saved[:-1]))
    rejected(lambda:d.panel(root))


if __name__=='__main__':
    match()
    leaves()
    with TemporaryDirectory() as tmp:
        masks(Path(tmp))
    print('PASS fixed deals, swaps, truncation, group SE, shrinkage, 500-case pairing, zero denominator, interaction, map, corruption checks')

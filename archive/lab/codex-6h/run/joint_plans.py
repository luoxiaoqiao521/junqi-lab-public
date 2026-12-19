"""D10 gates. Separate clock and data dependency checks for the only prototype."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import json
import sys
import plans as p

D=p.BASE+'joint/'
H=p.BASE+'belief/'
NET='data/derived/hv4/c6-joint.bin'
FEATS=p.LAB+'joint_features.h'
MODEL=p.LAB+'joint_model.h'
KEYS={'joint-fit':{'JOINT_DATA_OK'},'joint-probe':{'JOINT_OFFLINE_PASS'},'joint-screen':{'JOINT_ROOTS_PASS'}}
START=datetime.fromisoformat('2026-12-15T18:47:03Z')


def allowance(key,now):
    end=START+timedelta(minutes=55 if key=='joint-fit' else 110)
    first=datetime.fromisoformat(p.loads(p.BASE+'session_budget.json')['b1_end'])
    if now<first:
        end=min(end,first)
    if key=='joint-screen':
        start=datetime.fromisoformat(p.loads(D+'probe.json.run.json')['start'])
        end=min(end,start+timedelta(minutes=55))
    return min({'joint-fit':36,'joint-probe':5,'joint-screen':35}[key],int((end-now).total_seconds()/60)-1)


def fit(py):
    prefix=D+'train'
    paths=[prefix+x for x in ('.keys','.x','.y')]
    ref=D+'reference.bin'
    check=p.script(py,'synthetic','test_joint',['--cpp'],D+'synthetic.json',1,
                   [p.LAB+'joint_score.py',p.LAB+'joint_train.py',p.BINS+'c6_jverify.exe'],[])
    dump=p.native('c6_jdump','dump',[p.CHAMP,prefix,'32'],D+'dump.json',1,
                  [D+'j0.jsonl',p.LAB+'joint_dump.cpp',FEATS,*[p.BINS+f'j0/g-1-{i}.bin' for i in range(9400,11000)]],
                  ['synthetic'])
    train=p.script(py,'fit','joint_train',[prefix,dump['out'],NET,ref],D+'trained.json',1,
                   [dump['out'],*paths],['dump'])
    train['env'].update(OMP_NUM_THREADS='32',MKL_NUM_THREADS='32')
    parity=p.native('c6_jverify','parity',['parity',NET,prefix,ref,'32'],D+'parity.json',1,
                    [NET,ref,paths[0],paths[1],train['out'],FEATS,MODEL,p.LAB+'joint_eval.cpp'],['fit'])
    val=p.native('c6_jverify','score-h4',['eval',NET,p.CHAMP,H+'cases.txt','32'],D+'scores.jsonl',500,
                 [NET,parity['out'],H+'cases.txt',FEATS,MODEL,p.LAB+'joint_eval.cpp',p.LAB+'arena.h',
                  *[p.BINS+f'h4/g-1-{i}.bin' for i in range(2000,2400)]],['parity'])
    gate=p.script(py,'gate','joint_score',[val['out'],H+'0.jsonl'],D+'gate.json',1,
                  [val['out'],H+'0.jsonl',H+'report.json',H+'witness.json'],['score-h4'])
    return dict(question='Does one unweighted team-joint model beat HV3 hidden-identity log loss on 328 changed roots without >0.5% regression on 172 unchanged roots?',
                power=dict(n=164,sd=.03,effect=.005,note='Smaller slice has 164 game clusters (changed: 288). Report measured SD, CI and power on both.'),
                decides={'changed <0 and unchanged <= .005 relative':'test P56 and P32 on 64 fixed real games',
                         'either gate fails':'no live swap, no second model; close',
                         'any missing, mismatched, late or non-finite evidence':'no interpretation; close'},
                jobs=[check,dump,train,parity,val,gate])


def probe():
    j=p.native('c6_jlive','probe',['probe',p.CHAMP,NET,'0','0','32'],D+'probe.json',1,
               [NET,D+'gate.json',FEATS,MODEL,p.LAB+'joint_arena.cpp',p.LAB+'arena.h',
                *[p.BINS+f'h5/g-1-{i}.bin' for i in range(2400,2464)]])
    return dict(question='Is the joint model isolated and does it change at least 5% of real fixed-budget roots in a majority of games?',
                power=dict(n=64,sd=.30,effect=.08,note='Four decisions per independent game. Fixed P32 count, not a win-rate estimate.'),
                decides={'isolated with positive controls, >=5% and >32 games':'fixed 200 fresh pairs',
                         'other result or incomplete':'stop before screen'},jobs=[j])


def passed(x):
    return (x['isolation']==x['repeat']==48 and x['contacts']>0 and x['visible_control']==32 and
            x['visible_changed']>0 and x['champion_agreements']==x['decisions']==256 and x['games']==64 and
            x['rate']>=.05 and x['games_changed']>32 and x['ms_a']>0 and x['ms_b']>0)


def screen():
    return p.screen('joint-screen','c6_jlive',NET,3250,200,35,
                    [D+'probe.json',D+'gate.json',FEATS,MODEL,p.LAB+'joint_arena.cpp',p.LAB+'arena.h'])


def create(key,py):
    p.PRIOR.update(KEYS)
    last=p.prereqs(key)
    assert p.loads(H+'report.json')['decision']['selected']=='0' and p.loads(H+'witness.json')['same_index_and_ply']
    maximum=allowance(key,datetime.now(timezone.utc))
    assert maximum>={'joint-fit':10,'joint-probe':2,'joint-screen':10}[key], 'BLOCK_EXPIRED'
    if key=='joint-fit':
        assert Path(py).is_file() and not Path(NET).exists()
        assert p.loads(D+'j0.jsonl.run.json')['status']=='done'
        games=[json.loads(x) for x in Path(D+'j0.jsonl').read_bytes().splitlines()]
        assert [x['index'] for x in games]==list(range(9400,11000))
        assert all(x['plies']>0 and x['result'] in (1,2,3,4) for x in games)
        info=fit(py)
        assert all(Path(x).is_file() for x in info['jobs'][1]['inputs'])
    else:
        assert p.loads(D+'gate.json')['gate'] and p.loads(D+'parity.json')['max_error']<1e-4
        if key=='joint-probe':
            info=probe()
        else:
            assert passed(p.loads(D+'probe.json'))
            info=screen()
    info.update(name=key,prior_ledger_utc=last,c6h_block=2,budget_minutes=maximum,threads=32)
    return info


if __name__=='__main__':
    key=sys.argv[1]
    q=create(key,Path(sys.argv[2]).resolve().as_posix() if key=='joint-fit' else None)
    with open('build/queues/'+key+'.json','x') as f:
        json.dump(q,f,indent=1)
        f.write('\n')
    print(key,len(q['jobs']),'jobs',q['budget_minutes'],'minutes')

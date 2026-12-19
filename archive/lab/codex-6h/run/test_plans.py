"""Validate queue shapes without running jobs or manufacturing a gate verdict."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import plans
import joint_plans as joint

sys.path.insert(0,str(Path('tools').resolve()))
import runq


def validate(plan,name,folder):
    q=Path(folder)/'q.json'
    q.write_text(json.dumps(dict(plan,threads=32,name=name)))
    parsed=runq.load(q)
    for j in parsed['jobs']:
        assert Path(runq.command(j)[0]).is_file()
        assert j['threads']==32
    assert len({j['out'] for j in parsed['jobs']})==len(parsed['jobs'])
    return parsed['jobs']


def main():
    with TemporaryDirectory() as folder:
        if Path(plans.BINS+'h4').exists():
            q=plans.loads('build/queues/headroom.json')
            assert q['name']=='headroom' and q['c6h_block']==2 and q['threads']==32
        else:
            q=plans.beliefs(sys.executable)
        jobs=validate(q,'diagnosis',folder)
        assert jobs[0]['cmd'][1:]==[plans.CHAMP,'h4','2000','2400','32']
        arms={j['id']:j for j in jobs[2:-1]}
        assert set(arms)==set(('aa','ru','0','1','2','3','4','5','6'))
        assert {j['cmd'][2] for j in arms.values()}=={jobs[1]['out']}
        assert arms['aa']['env']==dict(plans.ENV,AA='1')
        assert arms['ru']['env']==dict(plans.ENV,RUNNERUP='1')
        for k,j in arms.items():
            assert j['lines']==(32 if k=='aa' else 500)
            if k.isdigit():
                assert j['env']==dict(plans.ENV,TRUTH_SUB='1',FOLLOW='4',FOLLOW_TRUTH='1',
                                      VOI_MASK=k,VOI_ALPHA='1',VOI_WRONG='0')
        repair=Path('build/queues/headroom-matched.json')
        if repair.is_file():
            redone=validate(plans.loads(repair),'support',folder)
            assert [j['id'] for j in redone]==['closed-4','closed-3','closed-5','attribution']
            for j in redone[:-1]:
                original=arms[j['env']['VOI_MASK']]
                assert original['cmd'][1:]==j['cmd'][1:] and original['env']==j['env']
                assert original['out']!=j['out'] and j['lines']==500
                assert len([s for s in j['inputs'] if '/h4/g-' in s])==400
                assert j['out'] in redone[-1]['inputs']
            assert arms['4']['out'] not in redone[-1]['inputs']
        for start,n,minutes in [(1600,300,48),(2800,450,50)]:
            jobs=validate(plans.screen('leaf-screen','ol_live',plans.MODEL,start,n,minutes,[]),'ol1',folder)
            assert jobs[0]['lines']==2*n and jobs[1]['after']==['matches']
        trained=validate(dict(joint.fit(sys.executable),budget_minutes=30),'fit',folder)
        assert [j['id'] for j in trained]==['synthetic','dump','fit','parity','score-h4','gate']
        for j in trained[:4]:
            assert not any('h4/' in s or 'belief/' in s for s in j['inputs'])
        for j in trained[:5]:
            assert not any(s.endswith('/0.jsonl') for s in j['inputs'])
        assert trained[-1]['inputs'].count(joint.H+'0.jsonl')==1
        assert len([s for s in trained[1]['inputs'] if '/j0/g-' in s])==1600
        assert len([s for s in trained[4]['inputs'] if '/h4/g-' in s])==400
        probe=validate(dict(joint.probe(),budget_minutes=5),'probe',folder)[0]
        assert len([s for s in probe['inputs'] if '/h5/g-' in s])==64
        first=validate(joint.screen(),'screen',folder)[0]
        assert first['cmd'][1:]==['play',plans.CHAMP,joint.NET,'3250','200','32'] and first['lines']==400
        mock=dict(isolation=48,repeat=48,contacts=1,visible_control=32,visible_changed=1,champion_agreements=256,
                  decisions=256,games=64,rate=.05,games_changed=33,ms_a=1.,ms_b=1.)
        assert joint.passed(mock)
        for k,x in [('rate',.049),('games_changed',32),('contacts',0),('visible_changed',0),('champion_agreements',255)]:
            assert not joint.passed(dict(mock,**{k:x}))
    print('PASS fixed samples, executable paths, plans, diagnostic flags and shared cases')


if __name__=='__main__':
    main()

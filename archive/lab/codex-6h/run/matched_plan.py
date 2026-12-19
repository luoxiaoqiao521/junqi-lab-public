"""Complete the same headroom run with inventory-consistent partial class reveals."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import json

import plans as p


def plan():
    p.PRIOR['headroom-matched']={'INCOMPLETE_INVENTORY'}
    prior=p.prereqs('headroom-matched')
    initial=p.loads('build/queues/headroom.json')
    folder=p.BASE+'belief/'
    jobs={j['id']:j for j in initial['jobs']}
    for k,j in jobs.items():
        status=Path(j['out']+'.run.json')
        if k=='attribution':
            assert not status.exists()
            continue
        assert p.loads(status)['status']==('failed' if k=='4' else 'done')
    assert Path(folder+'4.jsonl.err').read_text().strip()=='inconsistent simulated inventory'
    now=datetime.now(timezone.utc)
    start=datetime.fromisoformat(p.loads(folder+'h4.jsonl.run.json')['start'])
    remaining=int((start+timedelta(minutes=50)-now).total_seconds()/60)-1
    assert remaining>=6
    new=[]
    # Run the failed arm first. All partial classes get identical support closure.
    for k in '435':
        job=jobs[k]
        x=p.native('c6_matched','closed-'+k,job['cmd'][1:],folder+'closed-'+k+'.jsonl',500,
                   [*job['inputs'][1+len(p.COMMON):],p.LAB+'matched.h',p.LAB+'ct5.cpp'],
                   [new[-1]['id']] if new else [],job['env'])
        assert x['env']['VOI_MASK']==k and x['cmd'][1:]==job['cmd'][1:]
        assert len([s for s in x['inputs'] if '/h4/g-' in s])==400
        new.append(x)
    old=jobs['attribution']
    inputs=[t for t in old['inputs'] if t!=folder+'4.jsonl']
    inputs.extend(j['out'] for j in new)
    inputs.extend(folder+k+'.jsonl.err' for k in ['aa','ru','0','1','2','3','4','5','closed-3','closed-4','closed-5'])
    score=p.script(old['cmd'][0],'attribution','matched_score',[folder],old['out'],1,inputs,[j['id'] for j in new])
    return dict(initial,name='headroom-matched',prior_ledger_utc=prior,budget_minutes=min(remaining,15),
                jobs=[*new,score],decides={**initial['decides'],'any recurrence or failed counterexample':'do not score, no prototype'})


if __name__=='__main__':
    q=plan()
    with open('build/queues/headroom-matched.json','x') as f:
        json.dump(q,f,indent=1)
        f.write('\n')
    print(q['name'],q['budget_minutes'],'min, same 500 decisions, unchanged class flags')

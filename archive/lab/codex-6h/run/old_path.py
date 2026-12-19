"""Reproduce the failed mask 4 with its original source and cases, without printing scores."""
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys

import plans as p

OLD='5599b1db1caf751aae97e033d6f09e6256c59e27'
FOLDER=p.BASE+'belief/'
STEM='ct5_witness'
EXE='c6_witness'
WITNESS=FOLDER+'old-assertion.jsonl'


def source():
    expected=p.loads(p.BINS+'ct5_clean.build.json')['inputs']
    old=subprocess.check_output(['git','show',OLD+':'+p.LAB+'ct5.cpp'])
    assert sha256(old).hexdigest()==expected['build/scratch_voi/ct5.cpp']
    for name,digest in expected.items():
        if name.endswith(('ct5.cpp','arena.h')):
            continue  # the arena is not included by this diagnostic
        assert sha256(Path(name).read_bytes()).hexdigest()==digest,name
    assert all(b'#include "arena.h"' not in f.read_bytes() for f in Path('build/scratch_voi').glob('*.h'))
    s=old.decode()
    # Do not edit run_case or any decision logic. Catch exceptions at the call boundary.
    s=s.replace('std::vector<Out> rows(cases.size());','std::vector<int> failed(cases.size(),0);')
    s=s.replace('rows[i]=run_case(panel,base,cases[i],oracle,control);','''try { (void)run_case(panel,base,cases[i],oracle,control); }
      catch (const std::exception& e) {
        if (std::string(e.what())!="inconsistent simulated inventory") throw;
        failed[i]=1;
      }''')
    a=s.index('    const auto& c=cases[i]; const auto& o=rows[i];')
    b=s.index('\n  }',a)
    s=s[:a]+r'''    const auto& c=cases[i];
    std::cout<<"{\"index\":"<<c.index<<",\"ply\":"<<c.ply<<",\"invalid\":"<<failed[i]<<"}\n";'''+s[b:]
    assert s.count('failed[i]')==2 and s.split('bool flag(')[0]==old.decode().split('bool flag(')[0]
    dest=Path('build/scratch_voi')/(STEM+'.cpp')
    with dest.open('xb') as f:
        f.write(s.encode())


def check():
    old=[json.loads(x) for x in Path(WITNESS).read_bytes().splitlines()]
    after=[json.loads(x) for x in Path(FOLDER+'closed-4.jsonl').read_bytes().splitlines()]
    assert len(old)==len(after)==500
    for x,y in zip(old,after,strict=True):
        assert (x['index'],x['ply'])==(y['index'],y['ply'])
        assert x['invalid']==int(y['invalid_before']>0)
    assert sum(x['invalid'] for x in old)==1
    print(json.dumps(dict(cases=len(old),inventory_failure=1,same_index_and_ply=True)))


def plan():
    p.PRIOR['headroom-witness']={'JOINT_CLEAR'}
    prior=p.prereqs('headroom-witness')
    q=p.loads('build/queues/headroom.json')
    arm=next(j for j in q['jobs'] if j['id']=='4')
    tool=p.LAB+'old_path.py'
    j=p.native(EXE,'witness',arm['cmd'][1:],WITNESS,500,[*arm['inputs'][1+len(p.COMMON):],
               arm['inputs'][0],tool,'build/scratch_voi/'+STEM+'.cpp'],env=arm['env'])
    test=dict(id='match',cmd=['python','-B',tool,'check'],out=FOLDER+'witness.json',lines=1,threads=32,
              inputs=[tool,p.LAB+'plans.py',WITNESS,FOLDER+'closed-4.jsonl'],after=['witness'])
    q.update(name='headroom-witness',prior_ledger_utc=prior,budget_minutes=4,jobs=[j,test],
             question='Does the exact pre-fix mask 4 replay fail on precisely the same case as the shadow counterexample?',
             decides={'exact equality for all 500':'retain registered route','any other result':'withhold decision and stop'})
    q['power']['note']='Deterministic audit of all inputs in the prior fixed panel, no scoring or additional observations.'
    with open('build/queues/headroom-witness.json','x') as f:
        json.dump(q,f,indent=1)
        f.write('\n')


if __name__=='__main__':
    {'source':source,'check':check,'plan':plan}[sys.argv[1]]()

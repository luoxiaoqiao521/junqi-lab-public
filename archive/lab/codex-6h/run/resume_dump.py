"""One interrupted run, original wall deadline. Repeat g3 in full; compare the old prefix, never splice it."""
import json
from pathlib import Path
import time

q = json.loads(Path('build/queues/c6-ol1.json').read_bytes())
first = json.loads(Path('build/c6h/parity.json.run.json').read_bytes())['start']
from datetime import datetime
deadline = datetime.fromisoformat(first).timestamp()+45*60-5
remain = int(deadline-time.time()-5)
assert 0<remain<45*60
assert json.loads(Path('build/c6h/ledger.jsonl').read_text().splitlines()[-1])['verdict']=='INTERRUPTED_G3_NO_OUTCOME'
q['name']='c6-ol1-resume'
q['budget_minutes']=round(remain/60,3)
q['deadline_utc']='2026-12-15T18:45:00Z'
q['decides']['byte mismatch']='discard reordered data, no training or new samples'
parity, g1, g3, dev, h5, train, gate = q['jobs']
out = 'build/c6h/'
bin_dir = 'data/derived/hv2/'
check = 'archive/lab/codex-6h/run/prefix_check.py'


def compare(name, short, full, after):
    return dict(id=name, cmd=['python',check,short,full],inputs=[check,short,full],threads=32,
                lines=1,out=out+name+'.json',after=[after])


g3.update(out=out+'g3-pool.json',threads=32,after=['g1','dev'])
g3['cmd'][0]=bin_dir+'c6_pool.exe'
g3['cmd'][-2:]=['32',out+'leaf-g3-pool.pos']
g3['inputs']=[p.replace('c6_ol_leaf.build','c6_pool.build') for p in g3['inputs']]
small = dict(g3,id='pool-smoke',cmd=[g3['cmd'][0],'g1','1','2000','2032','9','4','32',out+'pool-smoke.pos'],
             out=out+'pool-smoke.json')
first_check = compare('pool-proof',out+'pool-smoke.pos',out+'leaf-g1.pos','pool-smoke')
g3['after']=['pool-proof']
second_check = compare('g3-proof',out+'leaf-g3.pos',out+'leaf-g3-pool.pos','g3')
h5['after']=['g3-proof']
h5['cmd'][0]=bin_dir+'c6_pool.exe'
h5['inputs']=[p.replace('c6_ol_leaf.build','c6_pool.build') for p in h5['inputs']]
for key in ['cmd','inputs']:
    train[key]=[p.replace('leaf-g3.pos','leaf-g3-pool.pos') for p in train[key]]
q['jobs']=[parity,g1,dev,small,first_check,g3,second_check,h5,train,gate]
Path('build/queues/c6-ol1-resume.json').write_text(json.dumps(q,indent=1)+'\n')
print('Remaining original budget (s)',remain)

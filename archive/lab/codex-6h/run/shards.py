"""Use the original dump as 32 disjoint native jobs. Remain inside Run 1's first hard deadline."""
from datetime import datetime
import json
from pathlib import Path
import time

base='build/c6h/'
lab='archive/lab/codex-6h/run/'
b='data/derived/hv2/'
q=json.loads(Path('build/queues/c6-ol1.json').read_bytes())
parity,g1,g3,dev,h5,train,gate=q['jobs']
deadline=datetime.fromisoformat(json.loads(Path(base+'parity.json.run.json').read_bytes())['start']).timestamp()+45*60-10
remain=int(deadline-time.time()-5)
assert 0<remain<45*60
assert json.loads(Path(base+'ledger.jsonl').read_text().splitlines()[-1])['verdict']=='G3_SCHEDULING_FAIL'
q.update(name='c6-ol1-shards',budget_minutes=round(remain/60,3))
q['decides']['any byte mismatch']='stop OL1 without training'
exe=b+'c6_slice.exe'
stamp=b+'c6_slice.build.json'
check=lab+'prefix_check.py'
smoke=base+'clean-smoke.pos'
jobs=[parity,g1,dev]
jobs.append(dict(g3,id='clean-smoke',cmd=[exe,'g1','1','2000','2032','9','4','32',smoke],
                 inputs=[*g3['inputs'],stamp],out=base+'clean-smoke.json',threads=32,after=['g1','dev']))
jobs.append(dict(id='clean-proof',cmd=['python',check,smoke,base+'leaf-g1.pos'],
                 inputs=[check,smoke,base+'leaf-g1.pos'],out=base+'clean-proof.json',lines=1,threads=32,after=['clean-smoke']))
ids=[]
files=[]
for k in range(32):
    name=f'part{k:02}'
    lo,hi=[3500+i*5900//32 for i in (k,k+1)]
    pos=base+name+'.pos'
    jobs.append(dict(g3,id=name,cmd=[exe,'g3','1',str(lo),str(hi),'9','4','1',pos],
                     inputs=[*g3['inputs'],stamp],out=base+name+'.json',threads=1,after=['clean-proof']))
    files.extend([pos,base+name+'.json'])
    ids.append(name)
join=lab+'join.py'
jobs.append(dict(id='joined',cmd=['python',join],inputs=[join,*files,base+'leaf-g3.pos',base+'leaf-g3-pool.pos'],
                 out=base+'joined.json',lines=1,threads=32,after=ids))
h5['cmd'][0]=exe
h5['inputs'].append(stamp)
h5['after']=['joined']
for key in ('cmd','inputs'):
    train[key]=[s.replace('leaf-g3.pos','g3-complete.pos') for s in train[key]]
q['jobs']=jobs+[h5,train,gate]
with Path('build/queues/c6-ol1-shards.json').open('x') as f:
    json.dump(q,f,indent=1)
print('Remaining original budget (s)',remain)

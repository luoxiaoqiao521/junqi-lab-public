"""OL1 run 1. No legacy h1/h2 model selection. No dumping until numerical parity passes."""
import hashlib
import json
from pathlib import Path
import sys

source = Path(sys.argv[1]).resolve()
work = 'build/c6h/'
lab = 'archive/lab/codex-6h/run/'
bin_dir = 'data/derived/hv2/'
py = (source / 'build/venv-train/Scripts/python.exe').as_posix()
assert Path(py).is_file()
model = 'data/derived/hv3/b3-1.bin'
hv3 = json.loads(Path('tests/hv3/final.json').read_bytes())['four_dark']
assert hashlib.sha256(Path(model).read_bytes()).hexdigest()==hv3['model_sha256'] and hv3['hv1_share']==0
static = [model,'data/derived/hv1/weight3.model', 'data/derived/layout-lib/layouts.txt', 'tests/hv3/final.json',
          'tests/hv1/final.json','tests/hv1/plan.json','tests/hv1/profiles.json','tests/do2/plan.json',
          'tests/do1/plan.json', 'config/ruleset-selfplay.json', 'config/observation.json']
assert all(Path(p).is_file() for p in static)
assert json.loads(Path(work+'speed1.json').read_bytes())['us'] <= 29
assert json.loads(Path(work+'ledger.jsonl').read_text().splitlines()[-1])['verdict']=='GATE_SPEED_PASS'
assert json.loads(Path(work+'train-inputs.json').read_bytes())['files']==6400
assert not Path(bin_dir+'h5').exists()
jobs = []
hv = {'HV3_MODEL':model, 'HV3_KEEP':'0'}
env = dict(OPENBLAS_NUM_THREADS='16',OMP_NUM_THREADS='16',PYTHONDONTWRITEBYTECODE='1')
new = 'data/derived/hv4/c6-ol1.bin'


def evaluate(kind, weights, pos, after):
    tool = lab+'leaf_eval.py'
    jobs.append(dict(id=kind, cmd=[py,'-B',tool,kind,weights,pos], out=work+kind+'.json', lines=1, threads=32,
                     env=env, after=after, inputs=[tool,weights,pos,bin_dir+'c6_ol_check.exe',bin_dir+'c6_ol_check.build.json']))


def dump(group, start, end, threads, after):
    pos = work+'leaf-'+group+'.pos'
    inputs = static + [bin_dir+'c6_ol_leaf.build.json']
    if group=='h5':
        inputs.extend([work+'dev.jsonl', *[bin_dir+f'h5/g-1-{i}.bin' for i in range(start,end)]])
    else:
        inputs.append(work+'train-inputs.json')
    jobs.append(dict(id=group, cmd=[bin_dir+'c6_ol_leaf.exe',group,'1',str(start),str(end),'9','4',str(threads),pos],
                     out=work+group+'.json',lines=1,threads=threads,env=hv,after=after,inputs=inputs))
    return pos


evaluate('parity', work+'dummy-16.bin', (source/'build/ol0/leaf-g1-1.pos').as_posix(), [])
g1 = dump('g1',2000,2500,2,['parity'])
g3 = dump('g3',3500,9400,18,['parity'])
jobs.append(dict(id='dev',cmd=[bin_dir+'c6_dev_play.exe',model,'h5','2400','2800','12'], out=work+'dev.jsonl',
                 lines=400,threads=12,after=['parity'],inputs=static+[bin_dir+'c6_dev_play.build.json']))
dev = dump('h5',2400,2800,32,['g1','g3','dev'])
trainer = 'build/scratch_voi/ol_fast.py'
jobs.append(dict(id='train',cmd=[py,'-B',trainer,g1+','+g3,dev,new],out=work+'train.json',lines=1,threads=32,
                 env=dict(env,OF_SEEDS='3',OF_EPOCHS='4',OF_H1='16',OF_H2='16'),after=['h5'],inputs=[trainer,g1,g3,dev]))
evaluate('gate',new,dev,['train'])
q = dict(name='c6-ol1', c6h_block=1, budget_minutes=45, threads=32, jobs=jobs,
         question='Does frozen 3x16x16 reduce leaf-only log-loss by >=1.5% vs phase-calibrated do1::evaluate on 400 fresh HV3 games?',
         power=dict(effect=.0075,sd=.07,n=400,note='Native game-cluster SD checked again after the fixed run. No sample extension.'),
         decides={'rel <= -0.015 and upper 95% CI < 0':'isolation and P32 then fixed 300 pairs if passed',
                  'otherwise':'record OFFLINE_FAIL and switch to belief diagnosis',
                  'parity or completeness error':'do not interpret, fix evidence within original budget or switch',
                  'budget expired':'preserve partials and switch'})
Path('build/queues/c6-ol1.json').write_text(json.dumps(q,indent=1)+'\n')

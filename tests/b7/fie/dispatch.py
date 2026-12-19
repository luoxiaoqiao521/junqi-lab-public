"""Append a registration BEFORE launch, then emit a machine result or a failed receipt."""
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import re

ROOT=Path('D:/junqi-lab-b7')
MAIN=Path('D:/junqi-lab')
HERE=ROOT/'tests/b7/fie'
BASE=MAIN/'build/b7'
RUNQ=MAIN/'tools/runq.py'
PY=MAIN/'build/venv-train/Scripts/python.exe'
LEDGER=BASE/'ledger.jsonl'
T0=datetime.fromisoformat('2026-12-16T16:05:34+00:00')
FENCE=T0+timedelta(minutes=210)
B3='b3-1'


def now():
    return datetime.now(timezone.utc)


def read(p):
    return json.loads(p.read_bytes())


def history():
    return [json.loads(line) for line in LEDGER.read_bytes().splitlines()] if LEDGER.exists() else []


def append(row):
    with LEDGER.open('a',encoding='utf-8') as f:
        f.write(json.dumps(dict(time=now().isoformat(),**row),allow_nan=False)+'\n')
        f.flush()
        os.fsync(f.fileno())


def create(path,data):
    with path.open('x',encoding='utf-8') as f:
        json.dump(data,f,indent=1,allow_nan=False)
        f.write('\n')


def update(status):
    path=BASE/'STATUS.md'
    tmp=path.with_suffix('.tmp')
    tmp.write_text(status+'\n',encoding='utf-8')
    tmp.replace(path)


def prereg(conf,files,*,prepare_only=False):
    name=conf['name']
    if prepare_only:
        assert conf['kind']=='confirm' and conf['held_reason'] and name.endswith('-ready')
    else:
        assert 'held_reason' not in conf
    assert re.fullmatch(r'[a-z0-9_-]+',name)
    assert now()<datetime.fromisoformat(conf['stop'])<=T0+timedelta(minutes=330)
    lines=history()
    assert not lines or lines[-1]['event']!='preregister'
    assert not any(x['run']==name for x in lines)
    if lines and lines[-1].get('verdict','').endswith('HALT'):
        raise RuntimeError('explain sentinel first')
    best=lines[-1]['internal_best'] if lines else B3
    conf['internal_best']=best
    conf['python']=PY.as_posix() if conf.get('torch') else Path(sys.executable).as_posix()
    target=BASE/('plans' if prepare_only else 'runs')/name
    target.mkdir(parents=True,exist_ok=False)
    copy=target/'src'
    copy.mkdir()
    for f in sorted(HERE.glob('*.py')):
        if f.name!='build.py':
            shutil.copyfile(f,copy/f.name)
    # build.py needs the checkout location. Import it from the original module directory.
    conf['script']=(copy/conf['entry']).as_posix()
    assert Path(conf['script']).exists()
    config=target/'config.json'
    create(config,conf)
    output=target/('games.jsonl' if 'pairs' in conf else 'result.json')
    inputs=[config,*sorted(copy.glob('*.py')),*files]
    assert all(p.is_absolute() and p.is_file() for p in inputs)
    n=conf['power']
    assert n['source'] and n['n']>=(2*n['sd']/n['effect'])**2
    assert n['expected']>=n['effect']
    q=dict(name='b7-'+name,item='B7',question=conf['hypothesis'],power=n,
           decides={'pass':conf['success'],'fail gate':conf['fail'],'sentinel, timeout, missing':'halt and explain in ledger'},
           threads=32,budget_minutes=conf['minutes'],jobs=[dict(id=name,threads=32,
           cmd=[Path(sys.executable).as_posix(),'-B',(copy/'guard.py').as_posix(),config.as_posix()],
           inputs=[f.as_posix() for f in inputs]+[conf['python']],out=output.as_posix(),
           lines=(2*conf['pairs'] if 'pairs' in conf else 1),
           env=dict(PYTHONPATH=HERE.as_posix(),PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',
                    OMP_NUM_THREADS='32',MKL_NUM_THREADS='32',OPENBLAS_NUM_THREADS='1'))])
    qpath=MAIN/'build/queues'/(q['name']+'.json')
    create(qpath,q)
    if prepare_only:
        # This is deliberately not a pre-registration. No ledger or STATUS mutation.
        return qpath,output
    append(dict(event='preregister',run=name,hypothesis=conf['hypothesis'],expected=n['expected'],source=n['source'],
                required=conf['required'],kill=conf['kill'],minutes=conf['minutes'],pre_mortem=conf['risk'],
                next=q['decides'],internal_best=best,queue_sha256=sha256(qpath.read_bytes()).hexdigest()))
    previous=(BASE/'STATUS.md').read_text(encoding='utf-8')
    previous=previous.split('<!-- previous -->')[-1].strip()
    update(f"# B7 · {name} · registered {now().isoformat()}\n\n{conf['hypothesis']}\n\n"
           f"CPU-lock budget: {conf['minutes']} minutes. Next: {conf['success']}. If below gate: {conf['fail']}.\n\n"
           f"<!-- previous -->\n{previous}")
    return qpath,output


def finish(conf,out,rc):
    m=Path(str(out)+'.run.json')
    manifest=read(m) if m.is_file() else {}
    result={}
    if rc==0 and manifest.get('status')=='done':
        rc=subprocess.run([sys.executable,RUNQ,'check',out],cwd=MAIN).returncode
        if rc==0 and 'pairs' in conf:
            try:
                result=read(out.parent/'summary.json')
                if (result['value']['games_sha256']!=sha256(out.read_bytes()).hexdigest()
                        or manifest['lines']!=2*conf['pairs']):
                    raise ValueError('match line count or hash mismatch')
            except (ValueError,KeyError,OSError):
                result={}
                rc=1
        elif rc==0:
            result=read(out)
    row=dict(event='result',run=conf['name'],hypothesis=conf['hypothesis'],expected=conf['power']['expected'],
             source=conf['power']['source'],pre_mortem=conf['risk'],metric=result.get('metric','integrity'),
             value=result.get('value'),SE=result.get('SE'),minutes=manifest.get('seconds',0)/60,
             stages=result.get('stages',{}),verdict=result.get('verdict','HALT'),next=result.get('next','inspect failed receipt'),
             internal_best=result.get('internal_best',conf['internal_best']),rc=rc)
    if result:
        row['sha256']=sha256(out.read_bytes()).hexdigest()
    if result.get('card'):
        row['card']=result['card']
    append(row)
    latest=result.get('status','')
    if not latest:
        latest=(f"# B7  |  {now().isoformat()}\n\n{row['run']}  {row['verdict']}\n\n"
                f"internal_best = {row['internal_best']}  |  K1 pending  |  K2 raw export  |  K3 not ported\n\n"
                f"Baseline and coverage: {row['value']}\n\nNext: {row['next']}. Then evaluate the A probe and select its next gate.\n\n"
                f"Blockers: {'inspect failure before resuming' if rc else 'none'}. No playing strength measured.")
    update(latest)
    print(json.dumps({k:v for k,v in row.items() if k not in ('card','hypothesis','source','pre_mortem')}),flush=True)
    return rc


def launch(conf,files):
    path,out=prereg(conf,files)
    print('registered',conf['name'],path,flush=True)
    rc=subprocess.run([sys.executable,RUNQ,'run',path],cwd=MAIN).returncode
    return finish(conf,out,rc)


def native_files():
    paths=['tests/hv1/plan.json','tests/hv1/profiles.json','tests/hv1/final.json','tests/hv3/final.json',
           'tests/do1/plan.json','tests/do2/plan.json','config/ruleset-selfplay-cw-v2.json','config/observation-reveal.json',
           'config/ruleset.json','config/v5-search.json','config/dp-practice.json',
           'data/derived/layout-lib/layouts.txt','data/derived/hv3/b3-1.bin']
    return [MAIN/p for p in paths]+[HERE/'build.py',HERE/'dump.cpp',HERE/'raw.h',ROOT/'archive/lab/codex-6h/run/joint_features.h']


def raw(name,parts,tag,build):
    conf=dict(name=name,kind='raw',entry='export.py',tag=tag,build=build,parts=parts,minutes=18,stop=FENCE.isoformat(),
              hypothesis='Reproduce frozen b3-1 vs HV1 and extract every scheduled viewer row for B7 A without noncausal bytes',
              power=dict(n=400,sd=.06,effect=.018,expected=.051,kind='probe',
                         source='HV3 NOTES measured .051 nat over HV1. Paired cluster SD .06 planning estimate; exact coverage is deterministic.'),
              required='100% fixed games, no missing third or mismatched prefix; positive-control HV3 better than HV1 on h5',
              kill='any causal mismatch, invalid mask, missing sample or timeout',
              success='train A on 1600 with h5 only',fail='isolate and explain defect before training',
              risk='old replay ABI or loss-order mismatch')
    return launch(conf,native_files()+([] if build else [BASE/(tag+'.exe'),BASE/(tag+'.build.json')]))


if __name__=='__main__' and sys.argv[1:]==['initial']:
    sys.exit(raw('raw01',[['h5','h5',2400,2800],['tr12','j0',9800,11000],['tr04','j0',11000,11400],
                         ['cal','j0',9400,9800]],'raw01',True))

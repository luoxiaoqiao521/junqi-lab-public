"""Queue the integration suite and a read-only result audit on the exact B7 commit."""
import json
import os
import subprocess
import sys
from datetime import timedelta
from time import perf_counter
from pathlib import Path
from dispatch import BASE,ROOT,HERE,T0,PY,history,read,launch,now
from verify import audit,digest

STOP=T0+timedelta(minutes=330)
RECEIPT=ROOT/'docs/REPORTS/b7.md'
CHECK=ROOT/'tools/check.ps1'


def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT,text=True).strip()


def workspace():
    assert git('branch','--show-current')=='codex/b7-belief'
    assert not git('status','--porcelain=v1')
    for name in ('build','dist'):
        path=ROOT/name
        assert path.is_junction() and path.resolve()==(BASE/('check-'+name)).resolve()
    return git('rev-parse','HEAD')


def register(name):
    head=workspace()
    assert name.startswith('check') and now()+timedelta(minutes=15)<STOP
    cfg=dict(name=name,entry='full_check.py',kind='check',minutes=15,stop=STOP.isoformat(),head=head,
             hypothesis='The committed B7 implementation, report, archived measurements and ordinary product still pass all checks together.',
             required='exact HEAD, clean ticket scope, all B7 tests, no edits to tools or global complexity, all recorded scores, standard CHECK PASS',
             power=dict(n=1,sd=0,effect=1,expected=1,kind='probe',
                        source='Deterministic suite. The targeted B7 tests and score audit both passed before integration.'),
             kill='nonzero suite exit, dirty checkout or inconsistent measurement. No inference about strength from this check.',
             risk='a worktree-specific include, process environment or fixture may break the inherited full suite',
             success='preserve the same-commit log and deliver the measured comparison',
             fail='keep the failed log and resolve the diagnosed check error')
    return launch(cfg,[CHECK,RECEIPT,PY,ROOT/'ops/tasks/b7.json',ROOT/'archive/lab/b7/FINDINGS.md'])


def checked(args,log,env):
    print('RUN',' '.join(map(str,args)),file=log,flush=True)
    subprocess.run(args,env=env,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=True)


def final_status(cfg,counts):
    lines=[r for r in history() if r['event']=='result' and r.get('value') and
           r.get('metric','').startswith('paired game score') and r['verdict']!='CONTINUE']
    best=cfg['internal_best']
    game_lines=[]
    for row in lines:
        v=row['value']
        game_lines.append(f"- [{row['run']}](runs/{row['run']}/summary.json) {row['verdict']} "
                          f"{v['score']:.5f} ± {v['se']:.5f}, z {v['z']:.3f}, {v['elo']:+.2f} Elo, "
                          f"{v['pairs']} pairs, time {v['inclusive_ratio']:.4f}.")
    note='Promotion requires user decision.' if any(r['verdict']=='CONFIRM_PASS' for r in lines) else 'No promotion evidence.'
    extension=[r for r in history() if r['event']=='result' and r['run']=='wide01']
    train=f"j0 added {counts['extra_train']} sealed and {counts['unbatched_train']} preserved outside sealed batches. "
    if extension:
        train+=f"Data refit [wide01](runs/wide01/result.json) {extension[-1]['verdict']}."
    else:
        train+="No refit before the offline cutoff."
    return (f"# B7 · CHECK PASS · {cfg['head'][:12]}\n\n"
            f"Internal best on h5 [{best}](runs/{best}/card.json). [Frozen root](runs/a01gate/card.json). "
            "[Combined player](runs/mixadj/result.json). [Full check](check.log).\n\n"
            +'\n'.join(game_lines)+f"\n\nK1 147s. K2 no old trajectory re-export. K3 zero misses. "
            f"Rechecked {counts['verified_games']} game rows including separate timing blocks. {train}\n\n"
            f"Next 1. Preserve fixed samples and current champion. 2. Review the result before any new experiment. "
            f"Blockers: {note} C0 prepared only.")


def run(path):
    cfg=read(path)
    assert workspace()==cfg['head']
    tmp=BASE/'tmp'
    tmp.mkdir(exist_ok=True)
    env=dict(os.environ,CPATH=str(ROOT/'tests/hv3'),GIT_CONFIG_COUNT='0',TEMP=str(tmp),TMP=str(tmp),
             OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',PYTHONUTF8='1')
    env.pop('PYTHONPATH',None)
    log=path.parent/'check.log'
    start=perf_counter()
    with log.open('x',encoding='utf-8') as out:
        print('CHECK HEAD',cfg['head'],file=out,flush=True)
        checked(['git','diff','--check','13e42605','HEAD'],out,env)
        checked(['git','diff','--exit-code','13e42605','--','tools','ops/complexity.json'],out,env)
        checked([sys.executable,'-B','tools/agent_lint.py','--receipt',RECEIPT],out,env)
        checked([PY,'-B','-m','unittest','discover','-s',HERE,'-p','test_*.py'],out,env)
        counts=audit(pending=cfg['name'])
        print('AUDIT',json.dumps(counts),file=out,flush=True)
        before=perf_counter()
        checked(['pwsh','-NoProfile','-File',CHECK,'-Ticket','b7'],out,env)
    assert b'CHECK PASS elapsed_seconds=' in log.read_bytes()
    assert workspace()==cfg['head']
    subprocess.run([sys.executable,'-B','tools/agent_lint.py','--log',log],cwd=ROOT,check=True,
                   stdout=sys.stderr,stderr=sys.stderr,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    with (BASE/'check.log').open('xb') as dest:
        dest.write(log.read_bytes())
    assert digest(BASE/'check.log')==digest(log)
    return dict(metric='engineering acceptance',value=dict(head=cfg['head'],log_sha256=digest(log),audit=counts),
                SE=None,verdict='CHECK_PASS',internal_best=cfg['internal_best'],next=cfg['success'],
                stages=dict(tests_and_audit=before-start,check=perf_counter()-before),status=final_status(cfg,counts))


if __name__=='__main__':
    if sys.argv[1]=='register':
        sys.exit(register(sys.argv[2]))
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))

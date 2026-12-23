"""tools/runq.py: refuses unplanned or underpowered queues, skips finished jobs, reruns partial or stale ones, isolates env flags."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
import time
from tempfile import TemporaryDirectory


def verify_deadline(d, q, call, plan):
    budget = d / 'build/c6h/session_budget.json'
    budget.parent.mkdir(parents=True)
    now = datetime.now(timezone.utc)
    for minutes in [(2, 90, 90), (-1, 2, 90), (-1, 90, 2), (-2, -1, -1)]:
        budget.write_text(json.dumps({key: (now + timedelta(minutes=m)).isoformat()
                                      for key, m in zip(('b1_end', 'b2_end', 'hard_stop'), minutes)}))
        blocked = call('run', str(q))
        assert blocked.returncode and 'BLOCK_EXPIRED' in blocked.stderr and not (d / 'a.out').exists()
        assert call('status', str(q)).returncode == 0, 'expired runs still need status/check'
    budget.write_text(json.dumps(dict(b1_end=(now - timedelta(minutes=1)).isoformat(),
                                      b2_end=(now + timedelta(hours=1)).isoformat(),
                                      hard_stop=(now + timedelta(hours=1)).isoformat())))
    q.write_text(json.dumps(dict(plan, c6h_block=1)))
    assert 'BLOCK_EXPIRED' in call('run', str(q)).stderr, 'old block reopened after rollover'
    slow = dict(id='slow', cmd=['python', '-c', 'import time; time.sleep(20); print(1)'],
                out=str(d / 'slow.out'), lines=1)
    q.write_text(json.dumps(dict(plan, c6h_block=2, budget_minutes=.04, jobs=[slow])))
    expired = call('run', str(q))
    assert expired.returncode and 'BLOCK_EXPIRED' in expired.stderr
    assert json.loads((d / 'slow.out.run.json').read_text())['rc'] == 124
    assert not (d / 'cpu.lock').exists(), 'timed-out job leaked the CPU lock'
    (d / 'cpu.lock').mkdir()
    (d / 'cpu.lock/owner.json').write_text(json.dumps({'pid': os.getpid()}))
    q.write_text(json.dumps(dict(plan, c6h_block=2, budget_minutes=.015)))
    expired = call('run', str(q))
    assert expired.returncode and 'BLOCK_EXPIRED' in expired.stderr
    assert not any((d / 'cpu.queue').iterdir()) and not (d / 'a.out').exists()
    (d / 'cpu.lock/owner.json').unlink()
    (d / 'cpu.lock').rmdir()
    budget.unlink()
    assert 'BLOCK_EXPIRED' in call('run', str(q)).stderr, 'lost budget silently bypassed'
    q.write_text(json.dumps(plan))


def fixture(root, d):
    # Keep fixture runs independent of the checkout's real session clock.
    subprocess.run(['git', 'init', '-q', str(d)], check=True)  # without the test's env, cpu_lock looks for its lock in the repository
    (d / 'tools').mkdir()
    for name in ('runq.py', 'cpu_lock.py', 'ev_rank.py'):
        shutil.copyfile(root / 'tools' / name, d / 'tools' / name)
    return [sys.executable, str(d / 'tools/runq.py')]


def verify_detach(d, call, plan, q):
    """A detached queue keeps running without the caller and finishes."""
    plan['ev_row'] = 'infra'  # a detached process does not inherit the environment
    plan['jobs'][:] = [dict(id='z', cmd=['python', '-c', 'print(7)'], out=str(d / 'z.out'), lines=1, threads=1)]
    q.write_text(json.dumps(plan))
    assert 'detached pid' in call('run', '--detach', str(q)).stdout
    deadline = time.monotonic() + 60
    while call('check', str(d / 'z.out')).returncode and time.monotonic() < deadline:
        time.sleep(0.2)
    assert call('check', str(d / 'z.out')).returncode == 0, 'detached queue did not finish'


def verify(root):
    with TemporaryDirectory(prefix='inv-runq-') as directory:
        d = Path(directory)
        env = dict(os.environ, JUNQI_CPU_LOCK_DIR=directory, RQ_FLAG='leaked')
        runq = fixture(root, d)

        def call(*args):
            return subprocess.run(runq + list(args), env=env, capture_output=True, text=True)

        src = d / 'src.txt'
        src.write_text('a\nb\nc\n')
        py = 'python'
        jobs = [
            dict(id='a', cmd=[py, '-c', f'print(open(r"{src}").read(), end="")'], out=str(d / 'a.out'), lines=3,
                 threads=1, inputs=[str(src)], env={'RQ_FLAG': 'mine'}),
            dict(id='b', cmd=[py, '-c', f'print(open(r"{d / "a.out"}").read(), end="")'], out=str(d / 'b.out'),
                 lines_of=str(d / 'a.out'), threads=1, after=['a'], inputs=[str(d / 'a.out')]),
            dict(id='c', cmd=[py, '-c', 'import os; print(os.environ.get("RQ_FLAG"))'], out=str(d / 'c.out'),
                 lines=1, threads=1),
            dict(id='e', cmd=[py, '-c', f'[print(l, end="") or print(l, end="") for l in open(r"{src}")]'],
                 out=str(d / 'e.out'), lines_of=str(src), lines_per=2, threads=1, inputs=[str(src)]),  # 2 arms per case
        ]
        plan = dict(name='t', question='q', decides={'x': 'y'}, power=dict(effect=0.5, sd=0.5, n=4), budget_minutes=5, threads=2, jobs=jobs)
        q = d / 'q.json'
        q.write_text(json.dumps({k: v for k, v in plan.items() if k != 'decides'}))
        assert call('run', str(q)).returncode != 0, 'a queue without a decides map must be refused'
        q.write_text(json.dumps(dict(plan, power=dict(effect=0.03, sd=0.45, n=500))))
        assert 'underpowered' in call('run', str(q)).stderr, 'an underpowered queue must be refused'
        q.write_text(json.dumps(dict(plan, budget_minutes=90)))
        assert call('run', str(q)).returncode != 0, 'a queue over 60 minutes must be refused'
        q.write_text(json.dumps(plan))
        verify_deadline(d, q, call, plan)
        r = call('run', str(q))
        assert r.returncode == 0, r.stdout + r.stderr
        assert (d / 'c.out').read_text().strip() == 'None', 'an env flag owned by another job leaked into c'
        assert call('check', str(d / 'a.out'), str(d / 'b.out'), str(d / 'c.out')).returncode == 0
        stamp = json.loads((d / 'c.out.run.json').read_text())['start']
        assert call('run', str(q)).returncode == 0
        assert json.loads((d / 'c.out.run.json').read_text())['start'] == stamp, 'a finished job was rerun'
        with open(d / 'a.out', 'r+b') as f:  # interrupted write: last row cut
            f.truncate(4)
        assert call('check', str(d / 'a.out')).returncode != 0, 'a cut output passed the check'
        src.write_text('a\nb\nc\nd\n')  # input changed: a and then b are stale
        jobs[0]['lines'] = 4
        q.write_text(json.dumps(plan))
        r = call('run', str(q))
        assert r.returncode == 0 and (d / 'b.out').read_text() == 'a\nb\nc\nd\n', r.stdout + r.stderr
        assert list(d.glob('a.out.partial-*')), 'the cut output was not kept aside'
        jobs.append(dict(id='f', cmd=[py, '-c', 'raise SystemExit(3)'], out=str(d / 'f.out'), lines=1, threads=1))
        jobs.append(dict(id='g', cmd=[py, '-c', 'print(1)'], out=str(d / 'g.out'), lines=1, threads=1, after=['f']))
        q.write_text(json.dumps(plan))
        assert call('run', str(q)).returncode != 0 and not (d / 'g.out').exists(), 'a dependent ran after a failure'
        assert 'f: failed' in call('status', str(q)).stdout
        jobs[-2:] = [dict(id='h', cmd=['no/such/program.exe'], out=str(d / 'h.out'), lines=1, threads=1)]
        q.write_text(json.dumps(plan))
        r = call('run', str(q))
        assert r.returncode != 0 and 'Traceback' not in r.stderr and 'h: failed' in call('status', str(q)).stdout, r.stderr
        sys.path.insert(0, str(root / 'tools'))
        import runq as runq_module
        assert runq_module.command({'cmd': ['tools/runq.py']})[0] == str(root / 'tools/runq.py'), 'relative program not resolved'
        verify_detach(d, call, plan, q)
        print('runq refuse/skip/partial/stale/env/failure/start-error/relative-path/detach checked')


if __name__ == '__main__':
    verify(Path(__file__).resolve().parents[2])

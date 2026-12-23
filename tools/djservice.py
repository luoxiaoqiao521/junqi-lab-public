"""Supervisor for a DeepJunqi move_train service run (replaces the unbounded restart loop in build/djtrain/<id>.cmd).

usage: python tools/djservice.py djt4

Runs move_train (resume from <run>/latest.pt if present, else the fresh-start arguments below), and:
- enforces the session end time in <run>/session.json (written by tools/datapanel.py): checked every 30 s, it creates
  <run>/stop, so move_train finishes its current update, saves latest.pt and exits;
- restarts move_train after a crash with a growing pause (60 s x failures), but gives up after 3 consecutive crashes
  that produced no new update (a deterministic crash would otherwise restart forever with the GPU idle);
- writes build/djtrain/<id>.done with the reason when it ends ('stopped', 'session end', 'crashed: ...').
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / 'build/djtrain'
PY = str(ROOT / 'build/venv-rocm/Scripts/python.exe')
ENV = {'PYTHONPATH': 'D:/junqi-dj/src;D:/junqi-dj/build', 'TORCH_BLAS_PREFER_HIPBLASLT': '0',
       'PYTORCH_CUDA_ALLOC_CONF': 'expandable_segments:True'}
WARM = str(ROOT / 'build/quarantine/deepjunqi/weights/junqi-policy-gen18118-obs256.pt')
# fresh-start arguments = ops/plans/djt4.json args (gen18118 config, lr / 8 for one GPU, minibatch 512, passes on)
FRESH = {'djt4': ['--warm-start', WARM, '--envs', '1536', '--minibatch', '512', '--epochs', '1', '--lr', '1.25e-6',
                  '--lr-end', '1.25e-6', '--damping', '0.005', '--damping-end', '0.005', '--target-kl', '0.1',
                  '--entropy', '0.004', '--greedy-fraction', '0', '--quiet-draw-penalty', '0.5',
                  '--quiet-draw-penalty-basis', 'opponent-pieces', '--max-plies', '800', '--length-penalty-start', '500',
                  '--length-penalty', '0.4', '--terminal-material', '1.0', '--headquarters-material', '0.0',
                  '--opening-plies', '20', '--opening-weight', '4.0', '--allow-pass', '--precision', 'bf16']}
MAX_FAILS = 3
NO_WINDOW = 0x08000000


def fresh_args(run_id, run):
    """Fresh-start arguments: FRESH[run_id], or <run>/fresh.json (a list of move_train arguments) for fork arms."""
    if (run / 'fresh.json').exists():
        return json.loads((run / 'fresh.json').read_text(encoding='utf-8'))
    return FRESH[run_id]


def updates(run):
    path = run / 'metrics.jsonl'
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding='utf-8', errors='replace').splitlines() if '"stage": "ppo"' in line)


def session_over(run):
    path = run / 'session.json'
    if not path.exists():
        return False
    try:
        sess = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return False
    return time.time() >= sess.get('end_time', float('inf')) or \
        ('end_games' in sess and updates(run) * 1536 >= sess['end_games'])


def rest_settings(run):
    """Optional rests from session.json: rest_every_hours (e.g. 2) and rest_minutes (e.g. 10); 0 = no rests."""
    try:
        sess = json.loads((run / 'session.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 0, 0
    return 3600 * float(sess.get('rest_every_hours', 0)), float(sess.get('rest_minutes', 10))


def keep_awake(on):
    """Hold (or release) a system-required power request so Windows idle sleep cannot pause an unattended session
    (2026-12-19: the machine slept at 21:45Z after 5 h without input, mid-run). Check: powercfg /requests -> SYSTEM."""
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    return ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


def main(run_id):
    keep_awake(True)
    run = BASE / run_id
    done = BASE / f'{run_id}.done'
    done.unlink(missing_ok=True)
    common = ['-X', 'utf8', '-m', 'junqi.move_train', '--ruleset', 'four-dark-v1', '--output-dir', run_id, '--device', 'cuda',
              '--threads', '8', '--updates', '0', '--checkpoint-every', '2', '--snapshot-weights-only',
              '--stop-file', f'{run_id}/stop']
    fails, reason = 0, 'stopped'
    log = open(BASE / f'{run_id}.log', 'a', encoding='utf-8')
    rest_every, rest_minutes = rest_settings(run)
    last_rest = time.time()
    while True:
        if (run / 'stop').exists() or (run / 'stop-line').exists():
            break
        if session_over(run):
            (run / 'stop').touch()
            reason = 'session end'
            break
        resume = ['--resume', f'{run_id}/latest.pt'] if (run / 'latest.pt').exists() else fresh_args(run_id, run)
        before = updates(run)
        log.write(f'[djservice {time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}] start move_train ({"resume" if resume[0] == "--resume" else "fresh"}), updates so far {before}\n')
        log.flush()
        proc = subprocess.Popen([PY] + common + resume, cwd=str(BASE), stdout=log, stderr=subprocess.STDOUT,
                                env=dict(os.environ, **ENV), creationflags=NO_WINDOW)
        resting = False
        while proc.poll() is None:
            time.sleep(30)
            if session_over(run) and not (run / 'stop').exists():
                (run / 'stop').touch()  # move_train ends after its current update and saves latest.pt
                reason = 'session end'
            elif rest_every and not resting and time.time() - last_rest >= rest_every and not (run / 'stop').exists():
                resting = True  # same clean exit as a pause; the supervisor removes the stop file after the rest
                (run / 'stop').touch()
        if resting and reason != 'session end':
            proc.wait()
            (run / 'stop').unlink(missing_ok=True)
            log.write(f'[djservice] rest {rest_minutes} min (every {rest_every / 3600:.1f} h), then resume from latest.pt\n')
            log.flush()
            end = time.time() + 60 * rest_minutes
            while time.time() < end and not (run / 'stop').exists() and not session_over(run):
                time.sleep(15)  # Pause in the desktop panel during a rest still ends the run
            last_rest = time.time()
            fails = 0
            if (run / 'stop-line').exists():  # the panel's stop line fired during the rest's last update
                break
            continue
        if (run / 'stop').exists():
            break
        fails = 0 if updates(run) > before else fails + 1
        log.write(f'[djservice] move_train exited with code {proc.returncode}; consecutive failures without progress: {fails}\n')
        log.flush()
        if fails >= MAX_FAILS:
            reason = f'crashed: {fails} restarts without a new update (exit code {proc.returncode}); see {run_id}.log'
            break
        time.sleep(60 * max(1, fails))
    keep_awake(False)
    done.write_text(reason + '\n', encoding='utf-8')
    log.write(f'[djservice] ended: {reason}\n')
    log.close()


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'djt4')

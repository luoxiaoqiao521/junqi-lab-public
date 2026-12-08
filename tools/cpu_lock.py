"""Run a CPU-heavy command under one machine-wide lock shared by all worktrees (AGENTS.md §7: heavy runs queue serially).

usage: python tools/cpu_lock.py -- <command> [args...]
"""
import json, os, subprocess, sys, time
from pathlib import Path


def lock_dir():
    if os.environ.get('JUNQI_CPU_LOCK_DIR'):  # tests only
        return Path(os.environ['JUNQI_CPU_LOCK_DIR']) / 'cpu.lock'
    common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], capture_output=True, text=True,
                            check=True, cwd=Path(__file__).resolve().parent).stdout.strip()
    return (Path(__file__).resolve().parent / common).resolve() / 'cpu.lock'


def alive(pid):
    out = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH'], capture_output=True, text=True).stdout
    return str(pid) in out


def my_turn(queue, ticket):
    """First come, first served: only the oldest live ticket may take the lock; dead waiters are dropped."""
    for entry in sorted(queue.iterdir()):
        if entry == ticket:
            return True
        if not alive(int(entry.name.split('-')[1])):
            entry.unlink(missing_ok=True)
            continue
        return False
    return True


def main():
    if sys.argv[1:2] != ['--'] or len(sys.argv) < 3:
        raise SystemExit(__doc__)
    lock, waited = lock_dir(), 0
    queue = lock.parent / 'cpu.queue'
    queue.mkdir(exist_ok=True)
    ticket = queue / f'{time.time_ns():020d}-{os.getpid()}'
    ticket.touch()
    while True:
        try:
            if not my_turn(queue, ticket):
                raise FileExistsError
            lock.mkdir()
            ticket.unlink(missing_ok=True)
            break
        except FileExistsError:
            if not lock.exists():  # waiting in the queue, not on a holder
                if waited % 60 == 0:
                    print(f'cpu_lock: queued ({waited}s)', file=sys.stderr, flush=True)
                time.sleep(10)
                waited += 10
                continue
            owner = lock / 'owner.json'
            try:
                holder = json.loads(owner.read_text(encoding='utf-8'))
                if not alive(holder['pid']):  # stale lock from a dead process
                    owner.unlink(missing_ok=True)
                    lock.rmdir()
                    continue
            except (OSError, ValueError, KeyError):
                pass  # owner file not written yet; wait
            if waited % 60 == 0:
                print(f'cpu_lock: waiting ({waited}s)', file=sys.stderr, flush=True)
            time.sleep(10)
            waited += 10
    try:
        (lock / 'owner.json').write_text(json.dumps({'pid': os.getpid(), 'cwd': os.getcwd(),
                                                     'command': sys.argv[2:]}), encoding='utf-8')
        sys.exit(subprocess.run(sys.argv[2:]).returncode)
    finally:
        (lock / 'owner.json').unlink(missing_ok=True)
        lock.rmdir()


if __name__ == '__main__':
    main()

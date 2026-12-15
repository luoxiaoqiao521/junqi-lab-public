"""Run a CPU-heavy command under one machine-wide lock shared by all worktrees (AGENTS.md §7: heavy runs queue serially).

usage: python tools/cpu_lock.py -- <command> [args...]
       python tools/cpu_lock.py --report [--days N]
"""
import argparse, json, os, re, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOLD_LIMIT = 1200
PRIVATE = re.compile(r'(?:data[/\\]+(?:raw|derived)|勇芳|\.(?:jq[mshlrg]|jgs)\b)', re.I)


def lock_dir():
    if os.environ.get('JUNQI_CPU_LOCK_DIR'):  # tests only
        return Path(os.environ['JUNQI_CPU_LOCK_DIR']) / 'cpu.lock'
    common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], capture_output=True, text=True, check=True,
                            cwd=Path(__file__).resolve().parent,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout.strip()
    return (Path(__file__).resolve().parent / common).resolve() / 'cpu.lock'


def alive(pid):
    """Ask the kernel directly; spawning tasklist every poll flashed console windows."""
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
        return True
    import ctypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # access denied: exists but not ours
    code = ctypes.c_ulong()
    try:
        return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
    finally:
        kernel.CloseHandle(handle)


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


def hold_report(path):
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', action='store_true', required=True)
    parser.add_argument('--days', type=int)
    args = parser.parse_args()
    if args.days is not None and args.days < 1:
        parser.error('--days must be positive')
    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days) if args.days else None
    if path.exists():
        with path.open(encoding='utf-8') as log:
            for line in log:
                row = json.loads(line)
                if row['seconds'] > HOLD_LIMIT and (cutoff is None or
                        datetime.fromisoformat(row['end']) >= cutoff):
                    print(line.rstrip())


def main():
    if sys.argv[1:2] == ['--report']:
        hold_report(lock_dir().parent / 'cpu_lock_holds.jsonl')
        return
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
    run_locked(lock, sys.argv[2:])


def run_locked(lock, argv):
    start = datetime.now(timezone.utc)
    started = time.monotonic()
    cwd = os.getcwd()
    command = subprocess.list2cmdline(argv)
    if PRIVATE.search(command) or PRIVATE.search(cwd):  # redact the records only; argv still runs
        command = cwd = '[redacted]'
    try:
        (lock / 'owner.json').write_text(json.dumps({'pid': os.getpid(), 'cwd': cwd, 'command': [command]
                                                     if cwd == '[redacted]' else argv}), encoding='utf-8')
        sys.exit(subprocess.run(argv).returncode)
    finally:
        seconds = time.monotonic() - started
        if seconds > HOLD_LIMIT:
            print(f'cpu_lock: warning: held for {seconds:.1f}s (limit {HOLD_LIMIT}s)',
                  file=sys.stderr, flush=True)
        row = dict(start=start.isoformat(), end=datetime.now(timezone.utc).isoformat(),
                   seconds=seconds, command=command[:200], cwd=cwd)
        try:
            with (lock.parent / 'cpu_lock_holds.jsonl').open('a', encoding='utf-8') as log:
                log.write(json.dumps(row) + '\n')
        finally:
            (lock / 'owner.json').unlink(missing_ok=True)
            lock.rmdir()


if __name__ == '__main__':
    main()

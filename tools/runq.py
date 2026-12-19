"""Resumable run queue: skip finished jobs, rerun partial ones, record what produced each output.

usage: python tools/runq.py run [--detach] <queue.json>   (--detach: survives the calling session; log next to the queue file)
       python tools/runq.py status [<queue.json> ...]   (default: every build/queues/*.json)
       python tools/runq.py check <output> [...]        (exit 0 only if every output is complete and current)

Queue file (JSON; relative paths are from the repo root):
  name, question, decides {outcome: next step}, budget_minutes (<= 60), threads (machine budget per wave),
  ev_row (docs/BACKLOG.md EV row passed to tools/cpu_lock.py as JUNQI_EV_ROW; else inherited from the environment),
  power {effect, sd, n}: smallest effect that would change the decision, per-case sd, cases per arm (n >= (2 sd / effect)^2),
  jobs: [{id, cmd [...], out, lines (int) | lines_of (path counted at start; x lines_per), threads, env {}, after [ids], inputs [paths]}]
A queue without a question, a decides map, enough cases for its effect or a budget within 60 minutes is refused.
Each output gets <out>.run.json: command, env, SHA-256 of the executable, inputs and file-valued env, status, times, lines.
A job is done only if its manifest says done, its output has the expected line count and every hash still matches.
Jobs run in waves (as many ready jobs as fit the thread budget), each wave under tools/cpu_lock.py.
"""
import hashlib, json, os, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def hidden():
    """Without a visible console (agent shells, detached runs) each console child would pop up its own window."""
    if os.name != 'nt':
        return 0
    import ctypes
    return 0 if ctypes.windll.kernel32.GetConsoleWindow() else NO_WINDOW
MAX_MINUTES = 60


def die(msg):
    raise SystemExit(f'runq: {msg}')


def session_deadline(q):
    """Optional per-checkout guard. Expiry never prevents status or artifact checks."""
    path = ROOT / 'build/c6h/session_budget.json'
    if not path.is_file() and 'c6h_block' not in q:
        return None
    if not path.is_file():
        die('BLOCK_EXPIRED: missing session budget')
    budget = json.loads(path.read_text(encoding='utf-8'))
    first, second, stop = (datetime.fromisoformat(budget[k]) for k in ('b1_end', 'b2_end', 'hard_stop'))
    now = datetime.now(timezone.utc)
    end = min(first if now < first or q.get('c6h_block') == 1 else second, stop)
    if (end - now).total_seconds() < q['budget_minutes'] * 60:
        die(f'BLOCK_EXPIRED: {q["name"]} cannot fit before {end.isoformat()}')
    return now.timestamp() + q['budget_minutes'] * 60


def load(path):
    q = json.loads(Path(path).read_text(encoding='utf-8'))
    for key in ('name', 'question', 'decides', 'power', 'budget_minutes', 'threads', 'jobs'):
        if not q.get(key):
            die(f'{path}: missing {key} (state the question and what each outcome decides before running)')
    p = q['power']
    if p['n'] < (2 * p['sd'] / p['effect']) ** 2:
        die(f'{path}: underpowered: n {p["n"]} < {(2 * p["sd"] / p["effect"]) ** 2:.0f} cases for effect {p["effect"]} at sd {p["sd"]}')
    if not 0 < q['budget_minutes'] <= MAX_MINUTES:
        die(f'{path}: budget_minutes must be within {MAX_MINUTES}')
    ids = [j['id'] for j in q['jobs']]
    if len(set(ids)) != len(ids):
        die(f'{path}: duplicate job ids')
    for j in q['jobs']:
        if not j.get('cmd') or not j.get('out') or ('lines' in j) == ('lines_of' in j) or 'lines_per' in j and ('lines' in j or type(j['lines_per']) is not int or j['lines_per'] < 1):
            die(f'{path}: job {j.get("id")} needs cmd, out and exactly one of lines / lines_of (lines_per: positive int, lines_of only)')
        if any(a not in ids[:ids.index(j['id'])] for a in j.get('after', [])):
            die(f'{path}: job {j["id"]} may only wait on earlier jobs')
    return q


def file(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def count(p):
    with open(p, 'rb') as f:
        return sum(1 for line in f if line.endswith(b'\n'))


def command(j):
    """'python' is this interpreter; a relative program path is from the repo root (Windows ignores cwd for it)."""
    cmd = [sys.executable if c == 'python' else c for c in j['cmd']]
    return [str(file(cmd[0])) if file(cmd[0]).is_file() else cmd[0], *cmd[1:]]


def hashed(j):
    """Executable, declared inputs and any env value that names an existing file."""
    paths = [command(j)[0], *j.get('inputs', []), *j.get('env', {}).values()]
    return {str(p): sha(file(p)) for p in paths if file(p).is_file()}


def manifest(j):
    return Path(str(file(j['out'])) + '.run.json')


def alive(pid):
    sys.path.insert(0, str(ROOT / 'tools'))
    from cpu_lock import alive as cpu_alive
    return cpu_alive(pid)


def state(j):
    m = manifest(j)
    if not m.exists():
        return 'pending'
    r = json.loads(m.read_text(encoding='utf-8'))
    if r['status'] == 'running':
        return 'running' if alive(r['pid']) else 'partial'
    if r['status'] != 'done':
        return r['status']
    out = file(j['out'])
    if not out.exists() or count(out) != r['lines'] or r['lines'] != r['expected']:
        return 'partial'
    if any(not file(p).is_file() or sha(file(p)) != h for p, h in r['hashes'].items()):
        return 'stale'
    return 'done'


def write(m, r):
    tmp = Path(str(m) + '.tmp')
    tmp.write_text(json.dumps(r, indent=1), encoding='utf-8')
    os.replace(tmp, m)


def wave(qpath, ids, deadline):
    """Run the given jobs side by side (called under cpu_lock)."""
    q = load(qpath)
    owned = {k for j in q['jobs'] for k in j.get('env', {})}  # never inherit another job's experiment flags
    base = {k: v for k, v in os.environ.items() if k not in owned}
    procs = []
    if deadline and time.time() >= deadline:
        die('BLOCK_EXPIRED: budget exhausted waiting for CPU lock')
    for j in (j for j in q['jobs'] if j['id'] in ids):
        if deadline and time.time() >= deadline:
            break
        out = file(j['out'])
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            os.replace(out, f'{out}.partial-{int(time.time())}')
        expected = j['lines'] if 'lines' in j else count(file(j['lines_of'])) * j.get('lines_per', 1)
        r = dict(queue=q['name'], id=j['id'], cmd=command(j), env=j.get('env', {}), hashes=hashed(j),
                 expected=expected, status='running', pid=os.getpid(), start=datetime.now(timezone.utc).isoformat())
        write(manifest(j), r)
        f, e = open(out, 'wb'), open(f'{out}.err', 'wb')
        try:
            p = subprocess.Popen(command(j), cwd=ROOT, env={**base, **j.get('env', {})}, stdout=f, stderr=e,
                                 creationflags=NO_WINDOW)
        except OSError as exc:  # cannot start: record it instead of leaving a dangling 'running' manifest
            e.write(str(exc).encode())
            p = subprocess.Popen([sys.executable, '-c', 'raise SystemExit(127)'])
        procs.append((j, r, p, f, e, time.monotonic()))
    failed = 0
    for j, r, p, f, e, t0 in procs:
        try:
            rc = p.wait(timeout=max(0, deadline - time.time()) if deadline else None)
        except subprocess.TimeoutExpired:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                p.kill()
            p.wait()
            rc = 124
        f.close(); e.close()
        lines = count(file(j['out']))
        ok = rc == 0 and lines == r['expected']
        r.update(status='done' if ok else 'failed', rc=rc, lines=lines, seconds=round(time.monotonic() - t0, 1),
                 end=datetime.now(timezone.utc).isoformat())
        write(manifest(j), r)
        print(f'runq: {j["id"]} {r["status"]} lines {lines}/{r["expected"]} rc {rc} {r["seconds"]}s', flush=True)
        failed += not ok
    return 1 if failed else 0


def run(qpath):
    q = load(qpath)
    deadline = session_deadline(q)
    start = time.monotonic()
    while True:
        st = {j['id']: state(j) for j in q['jobs']}
        if 'running' in st.values():
            die(f'{q["name"]}: a job is still running in another process; wait or check status')
        if 'failed' in st.values():
            die(f'{q["name"]}: failed {[k for k, v in st.items() if v == "failed"]}; read the .err files, fix, delete the manifest to retry')
        todo = [j for j in q['jobs'] if st[j['id']] != 'done']
        if not todo:
            print(f'runq: {q["name"]} DONE in {time.monotonic() - start:.0f}s', flush=True)
            return 0
        if time.monotonic() - start > q['budget_minutes'] * 60:
            if deadline:
                die('BLOCK_EXPIRED: queue budget exhausted')
            die(f'{q["name"]}: over its {q["budget_minutes"]}-minute budget with {len(todo)} jobs left')
        ready, used = [], 0
        for j in todo:
            if all(st[a] == 'done' for a in j.get('after', [])) and (not ready or used + j.get('threads', 1) <= q['threads']):
                ready.append(j['id'])
                used += j.get('threads', 1)
        if not ready:
            die(f'{q["name"]}: nothing ready; check job order')
        rc = subprocess.run([sys.executable, str(ROOT / 'tools/cpu_lock.py'), '--', sys.executable, __file__,
                             '_wave', str(qpath), str(deadline or 0), *ready], cwd=ROOT,
                            env=dict(os.environ, JUNQI_LOCK_DEADLINE=str(deadline or 0),
                                     **({'JUNQI_EV_ROW': q['ev_row']} if q.get('ev_row') else {})),
                            creationflags=hidden(), stdout=sys.stdout, stderr=sys.stderr).returncode
        if rc and deadline and time.time() >= deadline:
            die(f'BLOCK_EXPIRED: {q["name"]} reached its deadline')
        if rc:
            die(f'{q["name"]}: wave {ready} failed (rc {rc})')


def detach(qpath):
    """Start the queue in a process that outlives the calling agent session (Claude sessions end abruptly)."""
    q = load(qpath)
    log = Path(qpath).resolve().with_suffix('.log')
    if os.name == 'nt':  # a Popen child dies with the Claude session's job object (MX1 b3 and the P1 batch, 2026-12-18);
        # a process created through WMI is parented by WmiPrvSE, outside that job, with a hidden window
        cmd = f'cmd /c ""{sys.executable}" "{Path(__file__).resolve()}" run "{Path(qpath).resolve()}" >> "{log}" 2>&1"'
        ps = ("$si = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0}; "
              "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$env:RUNQ_CMD; "
              "CurrentDirectory=$env:RUNQ_DIR; ProcessStartupInformation=$si}; \"$($r.ReturnValue) $($r.ProcessId)\"")
        out = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True,
                             env=dict(os.environ, RUNQ_CMD=cmd, RUNQ_DIR=str(ROOT)), creationflags=NO_WINDOW).stdout.split()
        if len(out) != 2 or out[0] != '0':
            die(f'runq: WMI launch failed: {out}')
        print(f'runq: {q["name"]} detached pid {out[1]} (WMI); log {log}', flush=True)
        return 0
    flags = 0
    for extra in (0x01000000, 0) if os.name == 'nt' else (0,):  # break away from the session's job object if allowed
        try:
            p = subprocess.Popen([sys.executable, __file__, 'run', str(Path(qpath).resolve())], cwd=ROOT,
                                 stdout=open(log, 'ab'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 creationflags=flags | extra, start_new_session=os.name != 'nt')
            break
        except OSError:
            continue
    print(f'runq: {q["name"]} detached pid {p.pid}; log {log}', flush=True)
    return 0


def status(paths):
    paths = paths or sorted(str(p) for p in (ROOT / 'build/queues').glob('*.json'))  # finished queues live in done/
    for qpath in paths:
        q = load(qpath)
        st = [(j['id'], state(j)) for j in q['jobs']]
        done = sum(s == 'done' for _, s in st)
        print(f'{q["name"]}: {done}/{len(st)} done ({qpath})')
        for i, s in st:
            if s != 'done':
                print(f'  {i}: {s}')


def check(outs):
    bad = 0
    for out in outs:
        m = Path(str(file(out)) + '.run.json')
        r = json.loads(m.read_text(encoding='utf-8')) if m.exists() else None
        s = 'no manifest' if r is None else state({'out': out})
        if s != 'done':
            print(f'runq: {out}: {s}')
            bad += 1
    return 1 if bad else 0


def main(argv):
    if argv[:1] == ['run'] and len(argv) == 2:
        return run(argv[1])
    if argv[:2] == ['run', '--detach'] and len(argv) == 3:
        return detach(argv[2])
    if argv[:1] == ['status']:
        return status(argv[1:])
    if argv[:1] == ['check'] and len(argv) > 1:
        return check(argv[1:])
    if argv[:1] == ['_wave'] and len(argv) > 3:
        return wave(argv[1], set(argv[3:]), float(argv[2]))
    raise SystemExit(__doc__)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

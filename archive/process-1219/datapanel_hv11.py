"""Local data-engine console (PLAN_1219 P1): one Start button generates current-champion league games into the
training bank in batches, only while the shared CPU lock is free, on a capped number of CPUs with a rest between
batches; Stop ends the current batch. It also shows what the project is doing (backlog "now" line, scoreboard,
queues, CPU lock, GPU line) and the measured value of the data.

usage: python tools/datapanel.py            (window)
       python tools/datapanel.py --status   (same status as text, no window)
       python tools/datapanel.py --check    (self-check only; exit 1 if any problem)
       python tools/datapanel.py --run N    (headless Start until the bank holds N games; one panel at a time)
Latest version only (user, 2026-12-19): the generator is read from ops/generator.json; the panel refuses to generate
if the last promoted four-dark champion in ops/ladder.jsonl is not the registered one or any registered hash differs.
Self-check: the panel re-reads the project files on every refresh and lists what it cannot read or what is out of date,
with the command that fixes it; "safe fix" only repairs things that touch no tracked file.
Every action is appended to build/panel/ledger.jsonl. Local only, no network. Game files are never overwritten:
each batch starts after the highest index already in the bank, so a stopped batch is never rerun.
"""
import hashlib, json, os, subprocess, sys, threading, time
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN_FILE = ROOT / 'ops/generator.json'
GEN = json.loads(GEN_FILE.read_text(encoding='utf-8'))
BANK = ROOT / 'data/derived/fw1' / GEN['dir']   # current-champion league records (tests/ext/pool.h league stage)
LEDGER = ROOT / 'build/panel/ledger.jsonl'
RATE = GEN['rate_per_hour']                     # rate card until batches are measured
BANK_CAP = min(GEN['cap'], GEN['deals'][1] - GEN['deals'][0] + 1)
GPU_STATUS = ROOT / 'build/gpu/STATUS.json'     # written by the GPU line (job, started, eta); absent = idle
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# The window runs under pythonw.exe, which has no console. CREATE_NO_WINDOW is ignored for a GUI-subsystem child,
# so a pythonw child gets no console either, and every console program it starts (git, cpu_lock, the generator)
# opens its own visible window: about 100 flashes per refresh from forward_state's git calls. Start Python children
# with the console interpreter instead: under CREATE_NO_WINDOW it owns a hidden console that all descendants inherit.
PY = str(Path(sys.executable).with_name('python.exe')) if Path(sys.executable).name.lower() == 'pythonw.exe' else sys.executable
_FWD = {}  # cached restart-entry check, keyed by main's HEAD
DONE = re.compile(r'完成|暂停|关闭|放弃|done|closed', re.I)


def log(event, **kw):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    row = dict(time=datetime.now(timezone.utc).isoformat(timespec='seconds'), event=event, **kw)
    with LEDGER.open('a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')
    return row


def bank():
    lo, hi = GEN['deals']
    idx = sorted(i for i in (int(p.stem.split('-')[-1]) for p in BANK.glob('g-*.bin')) if lo <= i <= hi)
    return len(idx), (idx[-1] + 1 if idx else lo)


def _sha(path):
    p = Path(path) if Path(path).is_absolute() else ROOT / path
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def champion_problems():
    """Latest version only: the registered generator must belong to the last promoted four-dark champion."""
    out = []
    try:
        rows = [json.loads(l) for l in (ROOT / 'ops/ladder.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        last = [r for r in rows if r.get('promoted') and r.get('mode', 'four-dark') == GEN['mode']][-1]
        if not last['candidate'].startswith(GEN['champion'] + ' '):
            out.append(f"champion changed to {last['candidate'][:40]}: rebuild the generator and update ops/generator.json")
    except (OSError, ValueError, IndexError, KeyError) as e:
        out.append(f'cannot read the champion from ops/ladder.jsonl: {e}')
    for key, path in (('freeze_sha256', GEN['freeze']), ('exe_sha256', GEN['exe']),
                      ('league_config_sha256', GEN['league_config'])):
        if _sha(path) != GEN[key]:
            out.append(f'{path} does not match ops/generator.json {key}')
    return out


def gpu_status():
    try:
        g = json.loads(GPU_STATUS.read_text(encoding='utf-8'))
        return f"{g.get('job', '?')}（{g.get('started', '?')} 起，预计 {g.get('eta', '?')}）"
    except (OSError, ValueError):
        return '空闲'


def keep_awake(on):
    """Hold off sleep while generating (this process only; no global power setting is changed)."""
    if os.name == 'nt':
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))


def lock_owner():
    common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, capture_output=True, text=True,
                            creationflags=NO_WINDOW).stdout.strip()
    owner = (ROOT / common).resolve() / 'cpu.lock' / 'owner.json'
    if not owner.is_file():
        return None
    sys.path.insert(0, str(ROOT / 'tools'))
    from cpu_lock import alive
    try:
        o = json.loads(owner.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 'starting'
    return ' '.join(map(str, o.get('command', [])))[:120] if alive(o.get('pid', 0)) else None


def problems():
    """Everything the panel can detect as wrong or out of date; each item: (text, safe_fix or None)."""
    out = []
    back = ROOT / 'docs/BACKLOG.md'
    if not any(l.startswith('**') for l in back.read_text(encoding='utf-8').splitlines()):
        out.append(('docs/BACKLOG.md has no "now" line (a line starting with **)', None))
    try:
        rows = [json.loads(l) for l in (ROOT / 'ops/ladder.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        if not any(r.get('promoted') for r in rows):
            out.append(('ops/ladder.jsonl has no promoted row', None))
    except (OSError, ValueError) as e:
        out.append((f'ops/ladder.jsonl unreadable: {e}', None))
    head = subprocess.run(['git', 'rev-parse', 'main'], cwd=ROOT, capture_output=True, text=True,
                          creationflags=NO_WINDOW).stdout.strip()
    if _FWD.get('head') != head:  # forward_state runs ~150 git calls: only re-check when main moves
        _FWD.update(head=head, stale=subprocess.run([PY, str(ROOT / 'tools/forward_state.py'), '--check'], cwd=ROOT,
                                                    capture_output=True, creationflags=NO_WINDOW).returncode != 0)
    if _FWD['stale']:
        out.append(('CONTINUE out of date: python tools/forward_state.py --write, then commit', None))
    common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, capture_output=True, text=True,
                            creationflags=NO_WINDOW).stdout.strip()
    lock = (ROOT / common).resolve() / 'cpu.lock'
    if lock.is_dir() and not lock_owner():
        out.append(('CPU lock held by a dead process', 'stale_lock'))
    q = subprocess.run([PY, str(ROOT / 'tools/runq.py'), 'status'], cwd=ROOT, capture_output=True,
                       text=True, encoding='utf-8', errors='replace', creationflags=NO_WINDOW).stdout
    for line in q.splitlines():
        if line.startswith(' ') and line.strip().split(': ')[-1] in ('partial', 'failed', 'stale'):
            out.append((f'queue job {line.strip()}: rerun with runq run, or move the queue to build/queues/done/', None))
        elif not line.startswith(' ') and ' done (' in line:
            done, total = line.split(': ')[1].split(' done')[0].split('/')
            if done == total:
                out.append((f'finished queue still listed: {line.split(":")[0]}', 'file_done'))
    out += [(t, None) for t in champion_problems()]
    pending = sum('[pending]' in l for l in back.read_text(encoding='utf-8').splitlines() if l.startswith('- '))
    if pending:
        out.append((f'{pending} proposal(s) awaiting review in docs/BACKLOG.md', None))
    return out


def safe_fix():
    """Repair only what touches no tracked file: a lock left by a dead process, finished queues still listed."""
    fixed = []
    for text, kind in problems():
        if kind == 'stale_lock':
            common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, capture_output=True, text=True,
                                    creationflags=NO_WINDOW).stdout.strip()
            lock = (ROOT / common).resolve() / 'cpu.lock'
            (lock / 'owner.json').unlink(missing_ok=True)
            lock.rmdir()
            fixed.append(text)
        elif kind == 'file_done':
            name = text.split(': ')[-1]
            src = ROOT / 'build/queues' / f'{name}.json'
            if src.is_file():
                src.replace(ROOT / 'build/queues/done' / src.name)
                fixed.append(text)
    if fixed:
        log('safe_fix', fixed=fixed)
    return fixed


def _local(t):
    return t.astimezone().strftime('%m-%d %H:%M')


def queue_eta(now=None):
    """Running jobs: progress from output lines vs the manifest's expected count, ETA from elapsed time.
    Flags a job whose output already exceeds its declared line count (it will be marked failed at the end)."""
    now = now or datetime.now(timezone.utc)
    out = []
    for m in sorted((ROOT / 'build').rglob('*.run.json')):
        try:
            r = json.loads(m.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if r.get('status') != 'running':
            continue
        sys.path.insert(0, str(ROOT / 'tools'))
        from cpu_lock import alive
        if not alive(int(r.get('pid', 0))):
            out.append(dict(queue=r.get('queue'), job=r.get('id'), warning='process gone; job is partial (rerun or file it)'))
            continue
        data = Path(str(m)[:-len('.run.json')])
        lines = sum(1 for _ in data.open('rb')) if data.is_file() else 0
        start = datetime.fromisoformat(r['start'])
        el = (now - start).total_seconds()
        exp = max(1, int(r.get('expected', 1)))
        row = dict(queue=r.get('queue'), job=r.get('id'), lines=lines, expected=exp, minutes=round(el / 60, 1))
        if lines > exp:
            row['warning'] = 'output already exceeds the declared line count; the job will be marked failed'
        elif lines:
            left = el * (exp - lines) / lines
            row.update(eta=_local(now + timedelta(seconds=left)), minutes_left=round(left / 60))
        out.append(row)
    return out


def bank_curve(rows=None):
    """(time, bank size) after each finished batch, the measured rate and the projected time to the target."""
    rows = rows if rows is not None else ([json.loads(l) for l in LEDGER.read_text(encoding='utf-8').splitlines()
                                           if l.strip()] if LEDGER.is_file() else [])
    pts, rate = [], None
    ends = [r for r in rows if r.get('event') == 'batch_end' and r.get('games', 0) > 0]
    for r in ends:
        pts.append((r['time'], r.get('bank_after', r.get('games'))))
    mins = sum(r.get('minutes', 0) for r in ends[-5:])
    if mins > 0:
        rate = round(sum(r['games'] for r in ends[-5:]) / mins * 60)
    return dict(points=pts, measured_rate=rate or RATE, rate_source='measured' if rate else 'rate card')


def plan_timeline(start_minutes=0, now=None):
    """Remaining backlog rows in table order with projected finish times from the 预算（分） column."""
    now = now or datetime.now(timezone.utc)
    lines = (ROOT / 'docs/BACKLOG.md').read_text(encoding='utf-8').splitlines()
    head = next((l for l in lines if l.startswith('| 号 |')), None)
    if not head:
        return []
    cols = [c.strip() for c in head.strip('|').split('|')]
    if '预算（分）' in cols:
        bi, per = cols.index('预算（分）'), 1
    elif '时' in cols:  # EV table (2026-12-16 on): budget in hours, status in the 状态 column
        bi, per = cols.index('时'), 60
    else:
        return []
    si = cols.index('状态') if '状态' in cols else len(cols) - 1
    t, out = now + timedelta(minutes=start_minutes), []
    for l in lines[lines.index(head) + 2:]:
        if not l.startswith('|'):
            break
        c = [x.strip() for x in l.strip().strip('|').split('|')]
        if len(c) <= si or DONE.search(c[si]) or '待用户' in c[si]:
            continue
        if '分叉' in c[si] or '后台' in c[si]:  # runs in parallel: own worktree or idle-CPU background
            out.append(dict(item=c[0], budget=c[bi], projected_finish='parallel'))
            continue
        try:
            budget = round(float(c[bi]) * per)
        except ValueError:
            continue
        t += timedelta(minutes=budget)
        out.append(dict(item=c[0], budget=budget, projected_finish=_local(t)))
    return out


def status(target):
    n, nxt = bank()
    back = (ROOT / 'docs/BACKLOG.md').read_text(encoding='utf-8').splitlines()
    now = next((l for l in back if l.startswith('**')), '')
    ladder = [json.loads(l) for l in (ROOT / 'ops/ladder.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    best = [r for r in ladder if r.get('promoted')][-1:]
    queues = subprocess.run([PY, str(ROOT / 'tools/runq.py'), 'status'], cwd=ROOT, capture_output=True,
                            text=True, encoding='utf-8', errors='replace', creationflags=NO_WINDOW).stdout.strip()
    out = dict(bank=n, target=target, next_index=nxt, hours_left=round(max(0, target - n) / RATE, 1),
                cpu_lock=lock_owner() or 'free', now=now[:200], gpu=gpu_status(), value=GEN['value'],
                generator=f"{GEN['champion']} 联赛（{GEN['league_config']}），{GEN['threads']} 线程，批间歇 {GEN['rest_minutes']} 分",
                best=(f'{best[0]["candidate"]} {best[0]["gain"]:+} {best[0]["unit"]} ({best[0]["date"]})' if best else '-'),
                comparisons_since=(len(ladder) - ladder.index(best[0]) - 1) if best else len(ladder), queues=queues,
                running=queue_eta(), curve=bank_curve())
    left = max([r.get('minutes_left', 0) for r in out['running']] + [0])
    out['plan'] = plan_timeline(left)
    return out


def batch_queue(begin, count):
    name = f"{GEN['dir']}-{begin}"
    cfg = GEN['league_config']
    q = dict(name=name, item='P1',
             question=f"Data engine: {GEN['champion']} league ({cfg}), split {GEN['split']}, deals {begin}-{begin + count - 1}",
             decides={'all games written': 'next batch, if the panel is still running and the target is not reached',
                      'failure or stop': 'next batch starts after the highest existing index; this batch is not rerun'},
             power={'effect': 1, 'sd': 0, 'n': 1, 'expected': 1, 'kind': 'probe', 'source': 'data generation, no test'},
             budget_minutes=60, threads=GEN['threads'],
             jobs=[dict(id='games', cmd=[PY, str(ROOT / 'tools/affinity_run.py'), str(GEN['threads']), '--', GEN['exe'],
                                         'league', *GEN['inputs'], str(begin), str(count), GEN['dir'], str(GEN['seed']), cfg],
                        out=f'build/panel/{name}.jsonl', lines=count + 1, threads=GEN['threads'],
                        inputs=[GEN['exe'], cfg, 'tests/ext/config.json', GEN['freeze'], *GEN['inputs']])])
    path = ROOT / 'build/queues' / f'{name}.json'
    path.write_text(json.dumps(q, indent=1), encoding='utf-8')
    return path


class Runner:
    """Background loop: one batch at a time, only when the CPU lock is free; stop kills the current batch's tree."""
    def __init__(self, target, batch):
        self.target, self.batch, self.proc, self.stop_flag = target, batch, None, threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)

    def loop(self):
        bad = champion_problems()
        if bad:
            log('refused', problems=bad)
            return
        log('start', target=self.target, batch=self.batch, generator=GEN['champion'], config=GEN['league_config'])
        keep_awake(True)
        try:
            self._loop()
        finally:
            keep_awake(False)

    def _loop(self):
        while not self.stop_flag.is_set():
            n, nxt = bank()
            if n >= self.target:
                log('target_reached', bank=n)
                return
            if lock_owner():
                self.stop_flag.wait(60)
                continue
            count = min(self.batch, self.target - n)
            path, t0 = batch_queue(nxt, count), time.monotonic()
            log('batch_start', begin=nxt, count=count)
            self.proc = subprocess.Popen([PY, str(ROOT / 'tools/runq.py'), 'run', str(path)], cwd=ROOT,
                                         env=dict(os.environ, JUNQI_EV_ROW='data'),  # cpu_lock: idle data runs
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            rc = self.proc.wait()
            path.replace(ROOT / 'build/queues/done' / path.name)
            log('batch_end', begin=nxt, rc=rc, games=bank()[0] - n, bank_after=bank()[0],
                minutes=round((time.monotonic() - t0) / 60, 1))
            self.stop_flag.wait(60 * GEN['rest_minutes'])  # rest between batches (no temperature sensor readable)
        log('stopped', bank=bank()[0])

    def stop(self):
        self.stop_flag.set()
        if self.proc and self.proc.poll() is None:
            subprocess.run(['taskkill', '/PID', str(self.proc.pid), '/T', '/F'], capture_output=True,
                           creationflags=NO_WINDOW)


def summary_text(s, running):
    """The panel's status text (kept outside the window so tests can render it headless)."""
    def job(r):
        t = f"{r.get('queue')}/{r.get('job')}"
        if 'lines' in r:
            t += f" {r['lines']}/{r['expected']} 行，已 {r['minutes']} 分"
        if 'eta' in r:
            t += f"，预计 {r['eta']} 完（剩 {r['minutes_left']} 分）"
        return t + (f"，⚠{r['warning']}" if 'warning' in r else '')
    return (f"数据库 {s['bank']}/{s['target']} 局（下一牌号 {s['next_index']}，剩约 {s['hours_left']} 小时）  "
            f"产数：{'运行中' if running else '停止'}  CPU 锁：{s['cpu_lock']}  GPU：{s['gpu']}\n"
            f"生成器：{s['generator']}\n数据价值：{s['value']}\n"
            f"现在：{s['now']}\n冠军：{s['best']}；之后 {s['comparisons_since']} 次比较未晋升\n"
            + '在跑：' + ('；'.join(job(r) for r in s['running']) or '无') + '\n'
            + '计划预计：' + ('，'.join(f"{p['item']}→{p['projected_finish']}" for p in s['plan'][:10]) or '无')
            + f"\n产数速率 {s['curve']['measured_rate']} 局/时（{s['curve']['rate_source']}）")


def draw_curve(canvas, s):
    """Bank size over time (finished batches) with a dashed projection to the target at the measured rate."""
    canvas.delete('all')
    w, h, pad = max(canvas.winfo_width(), 400), 140, 30
    pts = [(datetime.fromisoformat(t), n) for t, n in s['curve']['points']]
    now, target, rate = datetime.now(timezone.utc), s['target'], s['curve']['measured_rate']
    end = now + timedelta(hours=max(0.1, (target - s['bank']) / max(rate, 1)))
    t0 = pts[0][0] if pts else now
    span = max((end - t0).total_seconds(), 1)
    x = lambda t: pad + (w - 2 * pad) * (t - t0).total_seconds() / span
    y = lambda n: h - pad + (2 * pad - h) * n / max(target, 1)
    canvas.create_line(pad, y(target), w - pad, y(target), fill='#ccc', dash=(2, 2))
    canvas.create_text(pad, y(target) - 8, text=f'目标 {target}', anchor='w', font=('Consolas', 8))
    seq = [(x(t), y(n)) for t, n in pts] + [(x(now), y(s['bank']))]
    if len(seq) > 1:
        canvas.create_line(*[c for p in seq for c in p], fill='#36c', width=2)
    canvas.create_line(x(now), y(s['bank']), x(end), y(target), fill='#36c', dash=(4, 3))
    canvas.create_text(w - pad, h - 10, text=f'预计达标 {_local(end)}（{rate} 局/时）', anchor='e', font=('Consolas', 8))


INSTANCE = ROOT / 'build/panel/panel.pid'


def claim_instance():
    """One panel at a time (two panels pressing Start would pick the same next deal index). Returns False if another
    live panel holds the claim; a claim left by a dead process is taken over."""
    sys.path.insert(0, str(ROOT / 'tools'))
    from cpu_lock import alive
    INSTANCE.parent.mkdir(parents=True, exist_ok=True)
    try:
        pid = int(INSTANCE.read_text(encoding='utf-8').strip())
        if pid != os.getpid() and alive(pid):
            return False
    except (OSError, ValueError):
        pass
    INSTANCE.write_text(str(os.getpid()), encoding='utf-8')
    return True


def window():
    import tkinter as tk
    from tkinter import messagebox, scrolledtext
    if not claim_instance():
        tk.Tk().withdraw()
        messagebox.showinfo('数据库面板', '面板已在运行（见任务栏）；只允许一个面板，避免两个面板撞同一牌号。')
        return
    root = tk.Tk()
    root.title(f'军棋研究台 · 数据引擎（{GEN["champion"]}）')
    target, batch = tk.IntVar(value=BANK_CAP), tk.IntVar(value=GEN['batch'])  # ~20 min: research queues wait little
    state = {'runner': None}
    text = tk.StringVar()
    tk.Label(root, textvariable=text, justify='left', anchor='w', font=('Consolas', 10)).pack(fill='x', padx=8, pady=6)
    bar = tk.Frame(root)
    bar.pack(fill='x', padx=8)
    tk.Label(bar, text=f'目标局数(≤{BANK_CAP}，牌号 {GEN["deals"][0]}–{GEN["deals"][1]})').pack(side='left')
    tk.Entry(bar, textvariable=target, width=8).pack(side='left')
    tk.Label(bar, text='每批局数(≤2000)').pack(side='left')
    tk.Entry(bar, textvariable=batch, width=6).pack(side='left')
    canvas = tk.Canvas(root, height=140, bg='white')
    canvas.pack(fill='x', padx=8)
    logbox = scrolledtext.ScrolledText(root, height=12, font=('Consolas', 9))
    logbox.pack(fill='both', expand=True, padx=8, pady=6)

    def start():
        if state['runner'] and state['runner'].thread.is_alive():
            return
        state['runner'] = Runner(min(target.get(), BANK_CAP), max(1, min(batch.get(), 2000)))
        state['runner'].thread.start()

    def stop():
        if state['runner']:
            state['runner'].stop()

    tk.Button(bar, text='开始产数', command=start).pack(side='left', padx=6)
    tk.Button(bar, text='停止', command=stop).pack(side='left')
    tk.Button(bar, text='安全修正', command=lambda: safe_fix()).pack(side='left', padx=6)
    checks = tk.StringVar()
    tk.Label(root, textvariable=checks, justify='left', anchor='w', fg='#a33', font=('Consolas', 9)).pack(fill='x', padx=8)

    def refresh():
        s = status(target.get())
        running = bool(state['runner'] and state['runner'].thread.is_alive())
        text.set(summary_text(s, running))
        draw_curve(canvas, s)
        if time.monotonic() - state.get('checked', -1e9) > 60:  # the self-check is the costly part: once a minute
            state['checked'], state['found'] = time.monotonic(), problems()
        found = state['found']
        checks.set('自检：' + ('无问题' if not found else '\n'.join(f'· {t}' + ('（可安全修正）' if k else '') for t, k in found)))
        rows = LEDGER.read_text(encoding='utf-8').splitlines()[-30:] if LEDGER.is_file() else []
        logbox.delete('1.0', 'end')
        logbox.insert('end', '\n'.join(rows))
        root.after(5000, refresh)

    refresh()
    root.protocol('WM_DELETE_WINDOW', lambda: (stop(), root.destroy()))
    root.mainloop()


if __name__ == '__main__':
    if sys.argv[1:] == ['--status']:
        print(json.dumps(status(BANK_CAP), ensure_ascii=False, indent=1))
    elif sys.argv[1:2] == ['--run'] and len(sys.argv) == 3:  # headless: same loop as Start, until the target
        if not claim_instance():
            sys.exit('another panel is running')
        r = Runner(min(int(sys.argv[2]), BANK_CAP), GEN['batch'])
        r.thread.start()
        r.thread.join()
    elif sys.argv[1:] == ['--check']:
        found = problems()
        print('\n'.join(t for t, _ in found) or 'panel self-check: no problems')
        sys.exit(1 if found else 0)
    else:
        window()

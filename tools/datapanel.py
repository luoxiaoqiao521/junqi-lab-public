"""Desktop console for the long-running training (军棋研究台 面板).

Start/pause the production training run (DeepJunqi move_train) and its panel evaluator, and see their progress: iteration, games, games/h,
the learning curve against the fixed panel, and running confirmations. Pausing creates the stop file: the run
finishes its current iteration (2-5 min), saves model + optimizer, and exits; Start resumes from there.
Nothing starts by itself (user, 2026-12-19): the PC is off in working hours, so the user starts it here.

usage: python tools/datapanel.py            (window)
       python tools/datapanel.py --status   (same status as text)
The previous HV11 data-generator panel is archived at archive/process-1219/datapanel_hv11.py.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Training run: DeepJunqi's own move_train on ROCm (plan ops/plans/djt3.json). Our ppo.py run prod1 is paused.
RUN = ROOT / 'build/djtrain/djt3'             # latest.pt, checkpoint_*.pt, metrics.jsonl, curve.jsonl
TRAIN_CMD = ROOT / 'build/djtrain/djt3.cmd'   # restart loop around python -m junqi.move_train
TRAIN_DONE = ROOT / 'build/djtrain/djt3.done'
NEEDLES = ('move_train', 'djt3')
PLAN = 'djt3'
GAMES_PER_SNAPSHOT = 3072  # 2 updates x 1536 games
PANEL_LOG = RUN / 'panel.log'
CONFIRMS = {'djw1 seg3-ema 对 HV13 确认（450 副）': (ROOT / 'build/p3b/djw1conf', 900)}
PY = str(ROOT / 'build/venv-train/Scripts/python.exe')
FLAGS = 0x08000000 | 0x00000200  # hidden console inherited by all descendants (no pop-ups); own group, so it outlives the panel


def _rows(path):
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if line.startswith('{'):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def _running(*needles):
    """True if a python process whose command line contains all needles is alive (log ages can't tell a paused run)."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | ForEach-Object { $_.CommandLine }")
    out = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True,
                         creationflags=0x08000000).stdout
    # skip lines that merely mention the needles inside an inline script (e.g. a status check calling this function)
    return any(all(n in line for n in needles) and '_running(' not in line and 'datapanel' not in line
               for line in out.splitlines())


def train_status():
    rows = [r for r in _rows(RUN / 'metrics.jsonl') if r.get('stage') == 'ppo']
    alive = _running(*NEEDLES)
    s = dict(running=alive and not (RUN / 'stop').exists(), pausing=alive and (RUN / 'stop').exists())
    if rows:
        last = rows[-1]
        s.update(iteration=last['update'], games=sum(r['games'] for r in rows), entropy=round(last['entropy'], 3),
                 draws=round(last['draws'] / max(1, last['games']), 3), updates=last.get('minibatches', '-'))
    snaps = sorted(RUN.glob('checkpoint_*.pt'))
    s['latest_snapshot'] = snaps[-1].name if snaps else None
    if len(snaps) >= 2:  # snapshots every 10 updates of 128 games
        dt = snaps[-1].stat().st_mtime - snaps[-2].stat().st_mtime
        s['games_per_hour'] = round(GAMES_PER_SNAPSHOT * 3600 / max(1.0, dt))
    else:
        s['games_per_hour'] = 0
    return s


def panel_status():
    curve = _rows(RUN / 'curve.jsonl')
    return dict(running=_running('panel.py', 'djt3') and not (RUN / 'stop-panel').exists(), curve=curve)


def confirm_status():
    out = {}
    for name, (folder, total) in CONFIRMS.items():
        scores = [r['score'] for p in sorted(folder.glob('w*.log')) for r in _rows(p) if 'pair' in r]
        out[name] = dict(games=len(scores), total=total, score=round(sum(scores) / len(scores), 3) if scores else None)
    return out


SEARCH = {'4 候选×深 16': ROOT / 'build/djs/a5-c4d16.jsonl', '8 候选×深 8': ROOT / 'build/djs/a5-c8d8.jsonl'}  # plan a5-probe


def search_status():
    """Position-level price of DJ search over HV14 greedy: mean (search - net) outcome on changed decisions."""
    out = {}
    for name, path in SEARCH.items():
        rows = _rows(path)
        diffs = [r['outcome_search'] - r['outcome_net'] for r in rows if r.get('changed') and 'outcome_net' in r]
        mean = sum(diffs) / len(diffs) if diffs else None
        se = (sum((d - mean) ** 2 for d in diffs) / max(1, len(diffs) - 1) / len(diffs)) ** 0.5 if len(diffs) > 1 else None
        out[name] = dict(searched=len(rows), changed=len(diffs), mean=mean, se=se)
    return out


def status():
    return dict(train=train_status(), panel=panel_status(), confirms=confirm_status(), search=search_status())


def start_training():
    alive = _running(*NEEDLES)
    (RUN / 'stop').unlink(missing_ok=True)  # a pausing run simply continues
    TRAIN_DONE.unlink(missing_ok=True)
    if not alive:
        subprocess.Popen(['cmd', '/c', str(TRAIN_CMD)], cwd=str(ROOT), creationflags=FLAGS)


def pause_training():
    RUN.mkdir(parents=True, exist_ok=True)
    (RUN / 'stop').touch()


def start_panel():
    alive = _running('panel.py', 'djt3')
    (RUN / 'stop-panel').unlink(missing_ok=True)
    if not alive:
        RUN.mkdir(parents=True, exist_ok=True)
        log = open(PANEL_LOG, 'a')
        subprocess.Popen([PY, '-X', 'utf8', str(ROOT / 'tests/p3b/panel.py'), str(RUN), '--dj', '--plan', PLAN], cwd=str(ROOT),
                         stdout=log, stderr=subprocess.STDOUT, creationflags=FLAGS)


def pause_panel():
    (RUN / 'stop-panel').touch()


def summary(s):
    t, p = s['train'], s['panel']
    state = '暂停中（本轮结束后停）' if t['pausing'] else ('运行中' if t['running'] else '已停')
    plan = json.loads((ROOT / 'ops/plans' / f'{PLAN}.json').read_text(encoding='utf-8'))
    lines = [f'训练 {PLAN}（{plan.get("lineage", "")}；DJ 派生）：{state}',
             '  与参考配置的偏差：' + '、'.join(plan.get('deviations', {})) if plan.get('deviations') else '  与参考配置无偏差']
    if 'iteration' in t:
        lines.append(f'  第 {t["iteration"]} 轮 · 累计 {t["games"]:,} 局 · 约 {t["games_per_hour"]:,} 局/时 · '
                     f'熵 {t["entropy"]} · 和率 {t["draws"]} · 本轮小批 {t["updates"]}')
    lines.append(f'  最新快照：{t["latest_snapshot"] or "无（每 2 轮存一份）"}（prod1 我方训练循环已暂停，可续）')
    lines.append(f'面板评测：{"运行中" if p["running"] else "已停"} · 已评 {len({r["snapshot"] for r in p["curve"]})} 个快照')
    latest = {}
    for r in p['curve']:
        if 'stop_triggered' in r:
            lines.append(f'  停止线触发：{r["stop_triggered"]}')
            continue
        latest[r['opponent']] = r
    for name, r in latest.items():
        if 'score' in r:
            lines.append(f'  对 {name}：{r["score"]:.3f}±{r["se"]:.3f}（第 {r["iteration"]} 轮，{r["games"]} 局）')
    for name, c in s['confirms'].items():
        score = f'，暂得 {c["score"]}' if c['score'] is not None else ''
        lines.append(f'{name}：{c["games"]}/{c["total"]} 局{score}（≥0.53 可晋升）')
    for name, q in s['search'].items():
        if q['changed']:
            lines.append(f'DJ 搜索局面探针 {name}：改着 {q["changed"]}/{q["searched"]}，改着胜负差 {q["mean"]:+.3f}±{q["se"] or 0:.3f}（目标 300 个改着）')
    sys.path.insert(0, str(ROOT / 'tools'))
    import plan
    for line in plan.status_lines():
        lines.append('计划 ' + line)
    lines.append('曲线只看趋势；晋升只看对现冠军的 450 副锁定确认。')
    return '\n'.join(lines)


def draw_curve(canvas, curve):
    canvas.delete('all')
    w, h = int(canvas.winfo_width() or 600), int(canvas.cget('height'))
    canvas.create_line(30, h / 2, w - 10, h / 2, fill='#ccc', dash=(3, 3))
    canvas.create_text(4, h / 2, text='0.5', anchor='w', font=('Consolas', 8))
    pts = [(r['iteration'], r['score']) for r in curve if r.get('opponent') == 'HV14' and 'score' in r]
    if not pts:
        canvas.create_text(w / 2, h / 2 - 12, text='对 HV14（现冠军）的曲线：等待第一个快照评测', fill='#888')
        return
    x0, x1 = min(i for i, _ in pts), max(max(i for i, _ in pts), min(i for i, _ in pts) + 1)
    xy = [(30 + (w - 40) * (i - x0) / (x1 - x0), h - 6 - (h - 12) * (sc - 0.25) / 0.5) for i, sc in pts]
    for a, b in zip(xy, xy[1:]):
        canvas.create_line(*a, *b, fill='#36c', width=2)
    for x, y in xy:
        canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill='#36c', outline='')
    canvas.create_text(w - 10, 8, text='对 HV14 得分（0.25–0.75）', anchor='e', font=('Consolas', 8), fill='#36c')


def window():
    import tkinter as tk
    root = tk.Tk()
    root.title('军棋研究台 · 训练面板')
    text = tk.StringVar()
    tk.Label(root, textvariable=text, justify='left', anchor='w', font=('Consolas', 10)).pack(fill='x', padx=8, pady=6)
    bar = tk.Frame(root)
    bar.pack(fill='x', padx=8)
    tk.Button(bar, text='开始训练', command=start_training).pack(side='left', padx=4)
    tk.Button(bar, text='暂停训练', command=pause_training).pack(side='left', padx=4)
    tk.Button(bar, text='开始面板评测', command=start_panel).pack(side='left', padx=12)
    tk.Button(bar, text='暂停面板评测', command=pause_panel).pack(side='left', padx=4)
    canvas = tk.Canvas(root, height=150, width=640, bg='white')
    canvas.pack(fill='x', padx=8, pady=6)

    def refresh():
        s = status()
        text.set(summary(s))
        draw_curve(canvas, s['panel']['curve'])
        root.after(10000, refresh)

    refresh()
    root.mainloop()


if __name__ == '__main__':
    if sys.argv[1:] == ['--status']:
        print(summary(status()))
    else:
        window()

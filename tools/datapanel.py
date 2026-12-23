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

from safe_file import write_json

ROOT = Path(__file__).resolve().parent.parent
# Training run: DeepJunqi's own move_train on ROCm (plan ops/plans/djt4.json). Our ppo.py run prod1 is paused.
RUN = ROOT / 'build/djtrain/djt4'             # latest.pt, checkpoint_*.pt, metrics.jsonl, curve.jsonl
SERVICE = ROOT / 'tools/djservice.py'         # supervisor: move_train resume/restart (bounded), session end time, rests
TRAIN_DONE = ROOT / 'build/djtrain/djt4.done'
NEEDLES = ('move_train', 'djt4')
PLAN = 'djt4'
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


def _commands(max_age):
    """Command lines of all Python processes, at most max_age seconds old (listing them takes 0.6 s)."""
    when, lines = _commands.seen
    if time.monotonic() - when > max_age:
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='pythonw.exe'\" | ForEach-Object { $_.CommandLine }")
        out = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, creationflags=0x08000000)
        if out.returncode:
            raise RuntimeError('cannot list the running processes: ' + (out.stderr or '')[:200])
        lines = out.stdout.splitlines()
        _commands.seen = (time.monotonic(), lines)
    return lines


_commands.seen = (float('-inf'), [])


def _running(*needles, max_age=2.0):
    """True if a python process whose command line contains all needles is alive (log ages can't tell a paused run)."""
    # skip lines that merely mention the needles inside an inline script (e.g. a status check calling this function)
    return any(all(n in line for n in needles) and '_running(' not in line and 'datapanel' not in line
               for line in _commands(max_age))


def train_status():
    rows = [r for r in _rows(RUN / 'metrics.jsonl') if r.get('stage') == 'ppo']
    alive = _running(*NEEDLES)
    service = _running('djservice.py', PLAN)
    s = dict(running=alive and not (RUN / 'stop').exists(), pausing=alive and (RUN / 'stop').exists(),
             resting=service and not alive,
             done=TRAIN_DONE.read_text(encoding='utf-8').strip() if TRAIN_DONE.exists() else '')
    if rows:
        last = rows[-1]
        recent = rows[-4:]
        secs = [r.get('rollout_seconds', 0) + r.get('optimize_seconds', 0) for r in recent]
        # measured: games / (rollout + optimize seconds) of the last 4 updates; pauses and rests are not counted
        s.update(iteration=last['update'], games=sum(r['games'] for r in rows), entropy=round(last['entropy'], 3),
                 draws=round(last['draws'] / max(1, last['games']), 3),
                 updates=(last.get('phase_seconds') or {}).get('minibatches', '-'),
                 games_per_hour=round(sum(r['games'] for r in recent) * 3600 / max(1.0, sum(secs))),
                 train_hours=round(sum(r.get('rollout_seconds', 0) + r.get('optimize_seconds', 0) for r in rows) / 3600, 2),
                 update_minutes=round(secs[-1] / 60, 1),
                 rollout_share=round(last.get('rollout_seconds', 0) / max(1.0, secs[-1]), 2))
    snaps = sorted(RUN.glob('checkpoint_*.pt'))
    s['latest_snapshot'] = snaps[-1].name if snaps else None
    return s


def panel_status():
    curve = _rows(RUN / 'curve.jsonl')
    return dict(running=_running('panel.py', 'djt4') and not (RUN / 'stop-panel').exists(), curve=curve)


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


# 键与 tests/p3b/tactics.py 的 METRICS 一致
TACTICS = [('engineer_mines', '撞雷的子里工兵占比'), ('flag_after_clear', '夺旗前排过雷'), ('flag_two_pieces', '两枚以上子参与夺旗'),
           ('flag_partner', '夺旗前搭档出过手'), ('punish_big', '敌大子被反杀'), ('bomb_top', '炸弹换到师长以上'),
           ('bomb_active', '炸弹主动出击'), ('attack_lost', '进攻白送子'), ('big_lost', '大子进攻阵亡'),
           ('clear_to_flag', '排雷后夺到该家旗')]


def layout_refusal():
    """Why PLAN may not be started: training must deal the human layouts (user ruling EVAL-human-layouts). '' = allowed."""
    args = json.loads((ROOT / f'ops/plans/{PLAN}.json').read_text(encoding='utf-8')).get('args', {})
    if Path(str(args.get('setup_policy') or '')).name == 'human-train.json':
        return ''
    return f'{PLAN} 用随机布局训练，增益不迁移到人类布局，已禁止启动。请先为人类布局训练建新计划。'


def refused():
    why = layout_refusal()
    if why:
        from tkinter import messagebox
        messagebox.showwarning('未启动', why)
    return bool(why)


def start_training():
    if refused():
        return
    alive = _running(*NEEDLES, max_age=0) or _running('djservice.py', PLAN)  # fresh: a second trainer must never start
    (RUN / 'stop').unlink(missing_ok=True)  # a pausing run simply continues
    (RUN / 'stop-line').unlink(missing_ok=True)  # starting again by hand overrides a fired stop line
    TRAIN_DONE.unlink(missing_ok=True)
    if not alive:
        RUN.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([PY, '-X', 'utf8', str(SERVICE), PLAN], cwd=str(ROOT), creationflags=FLAGS)


def start_session(hours=0.0, until='', games=0, focus='consolidate', rest_every_hours=0, rest_minutes=10):
    """Start training for a bounded session: hours, a clock time (HH:MM, local; tomorrow if already past) or a number
    of games; optional rests (stop after the current update, wait rest_minutes, resume) every rest_every_hours."""
    if refused():
        return
    end_time = None
    if hours:
        end_time = time.time() + 3600 * float(hours)
    elif until:
        hh, mm = (int(x) for x in until.split(':'))
        t = time.localtime()
        end_time = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, hh, mm, 0, 0, 0, -1))
        if end_time <= time.time():
            end_time += 86400
    rows = [r for r in _rows(RUN / 'metrics.jsonl') if r.get('stage') == 'ppo']
    done = sum(r['games'] for r in rows)
    snaps = sorted(RUN.glob('checkpoint_*.pt'))
    sess = dict(focus=focus, start=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                start_snapshot=snaps[-1].name if snaps else None)
    if end_time:
        sess['end_time'] = end_time
    if games:
        sess['end_games'] = done + int(games)
    if rest_every_hours:
        sess.update(rest_every_hours=float(rest_every_hours), rest_minutes=float(rest_minutes))
    RUN.mkdir(parents=True, exist_ok=True)
    write_json(RUN / 'session.json', sess, None)
    start_training()
    start_panel()


def session_text():
    path = RUN / 'session.json'
    if not path.exists():
        return '本次时段：未设（训练持续到手动暂停）'
    s = json.loads(path.read_text(encoding='utf-8'))
    if s.get('logged'):
        return '本次时段：已结束并记入 ops/sessions.jsonl'
    parts = []
    if s.get('end_time'):
        left = (s['end_time'] - time.time()) / 3600
        parts.append(f'到 {time.strftime("%H:%M", time.localtime(s["end_time"]))}（剩 {max(0, left):.1f} 小时）')
    if s.get('end_games'):
        parts.append(f'到累计 {s["end_games"]:,} 局')
    if s.get('rest_every_hours'):
        parts.append(f'每 {s["rest_every_hours"]:g} 小时休息 {s["rest_minutes"]:g} 分钟')
    return f'本次时段（{s.get("focus")}）：' + '，'.join(parts) + ('；已发停止，等本轮结束与最后快照评测' if s.get('stop_sent') else '')


def pause_training():
    RUN.mkdir(parents=True, exist_ok=True)
    (RUN / 'stop').touch()


def start_panel():
    if refused():
        return
    alive = _running('panel.py', 'djt4', max_age=0)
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
    state = ('暂停中（本轮结束后停）' if t['pausing'] else '运行中' if t['running'] else
             '休息中（到时自动续训）' if t['resting'] else ('已停：' + t['done'] if t['done'] else '已停'))
    plan = json.loads((ROOT / 'ops/plans' / f'{PLAN}.json').read_text(encoding='utf-8'))
    lines = [f'训练 {PLAN}（{plan.get("lineage", "")}；DJ 派生）：{state}',
             '  与参考配置的偏差：' + '、'.join(plan.get('deviations', {})) if plan.get('deviations') else '  与参考配置无偏差']
    if 'iteration' in t:
        lines.append(f'  第 {t["iteration"]} 轮 · 累计 {t["games"]:,} 局 · 实测训练 {t["train_hours"]} 小时 · '
                     f'近 4 轮 {t["games_per_hour"]:,} 局/时 · 末轮 {t["update_minutes"]} 分钟（对局占 {t["rollout_share"]:.0%}）')
        lines.append(f'  熵 {t["entropy"]} · 和率 {t["draws"]} · 本轮小批 {t["updates"]}')
    lines.append(f'  最新快照：{t["latest_snapshot"] or "无（每 2 轮存一份）"}')
    lines.append(session_text())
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


def tactics_text():
    """真人与最近几代模型的战术表（tests/p3b/tactics.py 写入）。只作描述，不参与奖励、过滤或晋升。"""
    path = ROOT / 'data/derived/human-dj/tactics.json'
    if not path.is_file():
        return '战术表：尚未测量（tests/p3b/tactics.py）'
    sys.path.insert(0, str(ROOT / 'tools'))
    table = json.loads(path.read_text(encoding='utf-8'))
    names = ['human'] + [k for k in table if k != 'human'][-3:]
    names = [k for k in names if k in table]
    lines = ['战术表（频率接近不等于质量接近；胜率才是标准）  ' + '  '.join(f'{"真人" if k == "human" else k:>12}' for k in names)]
    for key, label in TACTICS:
        cells = []
        for k in names:
            v, se = table[k]['values'][key]
            ref, rse = table['human']['values'][key] if 'human' in table else (v, 0)
            mark = '*' if k != 'human' and abs(v - ref) > 3 * (se * se + rse * rse) ** 0.5 else ' '
            cells.append(f'{100 * v:9.0f}%{mark} ')
        lines.append('  ' + label.ljust(20, '\u3000') + '  '.join(cells))
    lines.append('  * 与真人相差超过 3 倍误差')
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
    hours = tk.StringVar(value='3')
    tk.Label(bar, text='时长(小时)').pack(side='left')
    tk.Entry(bar, textvariable=hours, width=4).pack(side='left')
    until = tk.StringVar(value='')
    tk.Label(bar, text='或到(HH:MM)').pack(side='left')
    tk.Entry(bar, textvariable=until, width=6).pack(side='left')
    rest = tk.StringVar(value='0')
    tk.Label(bar, text='每N小时休10分').pack(side='left')
    tk.Entry(bar, textvariable=rest, width=3).pack(side='left')
    tk.Button(bar, text='按时段训练', command=lambda: start_session(hours=0 if until.get() else float(hours.get() or 0),
                                                           until=until.get(), rest_every_hours=float(rest.get() or 0))
              ).pack(side='left', padx=4)
    tk.Button(bar, text='暂停训练', command=pause_training).pack(side='left', padx=4)
    tk.Button(bar, text='开始面板评测', command=start_panel).pack(side='left', padx=12)
    tk.Button(bar, text='暂停面板评测', command=pause_panel).pack(side='left', padx=4)
    tactics = tk.StringVar()
    tk.Label(root, textvariable=tactics, justify='left', anchor='w', font=('MS Gothic', 10)).pack(fill='x', padx=8, pady=2)
    canvas = tk.Canvas(root, height=150, width=640, bg='white')
    canvas.pack(fill='x', padx=8, pady=6)

    def refresh():
        s = status()
        text.set(summary(s))
        tactics.set(tactics_text())
        draw_curve(canvas, s['panel']['curve'])
        root.after(10000, refresh)

    refresh()
    root.mainloop()


if __name__ == '__main__':
    if sys.argv[1:] == ['--status']:
        print(summary(status()))
        print(tactics_text())
    else:
        window()

"""Generate the two forward state files from the current plan and open tickets."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

from context_caps import closed_tickets, git, read_json
from task_scope import ROOT, TASK_DIR


CONTINUE = 'ops/CONTINUE.md'
PROGRESS = 'ops/progress.json'
PRACTICES = 'ops/PRACTICES.md'
STATUS = {'P': ('现行', '试行', '淘汰'), 'D': ('开放', '封顶', '关闭', '待用户')}
NEEDS = {'试行': '复审：', '淘汰': '换：', '封顶': '重开：', '关闭': '重开：'}


def practices(root):
    """Validate the curated practice and direction register; return status counts for the entry file."""
    lines = (root / PRACTICES).read_text(encoding='utf-8-sig').splitlines()
    if len(lines) > 150:
        raise ValueError(f'{PRACTICES} exceeds 150 lines: merge or drop retired entries first')
    counts, seen = {}, set()
    for number, line in enumerate(lines, 1):
        entry = re.match(r'- ([PD])(\d{2,3}) \[([^\]]+)\] (.+)', line)
        if not entry:
            continue
        kind, key, status, body = entry[1], entry[1] + entry[2], entry[3], entry[4]
        fields = body.split(' | ')
        has = lambda tag: any(field.startswith(tag) for field in fields[1:])
        if key in seen or status not in STATUS[kind]:
            raise ValueError(f'{PRACTICES}:{number}: duplicate id or bad status for {kind}')
        if not (has('因：') and has('源：')) or (status in NEEDS and not has(NEEDS[status])):
            raise ValueError(f'{PRACTICES}:{number}: {key} needs 因： and 源：' +
                             (f' and {NEEDS[status]}' if status in NEEDS else ''))
        for field in fields[1:]:
            if field.startswith('源：'):
                for ref in re.split(r'[，、, ]+', field[2:].strip()):
                    if ref and not (root / ref.split(':')[0]).is_file():
                        raise ValueError(f'{PRACTICES}:{number}: {key} source {ref} not found')
        seen.add(key)
        counts[status] = counts.get(status, 0) + 1
    if not seen:
        raise ValueError(f'{PRACTICES} has no entries')
    return counts


def render(root):
    text = (root / 'ops/forward.json').read_text(encoding='utf-8-sig')
    if len(text.splitlines()) > 25:
        raise ValueError('ops/forward.json exceeds 25 lines')
    plan = json.loads(text)
    steps, approvals, paused = plan['next'], plan['authorizations'], plan.get('paused', [])
    if not all(isinstance(rows, list) for rows in (steps, approvals, paused)) or not 1 <= len(steps) <= 3:
        raise ValueError('forward plan requires one to three steps and lists of authorizations and pauses')
    if not all(isinstance(line, str) and line.strip() and len(line.splitlines()) == 1
               and 'junqi-next:' not in line for line in [plan['milestone'], *steps, *approvals, *paused]):
        raise ValueError('forward plan entries must be nonempty single lines')
    closed = closed_tickets(root)
    pending = {}
    for path in (root / TASK_DIR).glob('*.json'):
        task = read_json(path)
        if path.stem != task['id'] or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', path.stem):
            raise ValueError('invalid ticket filename or id')
        if path.stem not in closed and task.get('brief'):
            pending[path.stem] = task['brief']
    current = plan.get('current')
    if current is None and len(pending) == 1:
        current = next(iter(pending))
    if (current is not None and current not in pending) or (current is None and pending):
        raise ValueError('ops/forward.json current must select an open ticket with a brief')
    main = git(root, 'log', '-1', '--format=%H', 'main', '--', '.',
               f':(exclude){CONTINUE}', f':(exclude){PROGRESS}')
    counts = practices(root)
    summary = ' · '.join(f'{k} {counts.get(k, 0)}' for k in (*STATUS['P'], *STATUS['D']))
    lines = ['# 串行续跑现役入口', '', f'Main {main}', '', plan['milestone'], '',
             f'做法与方向登记 [{PRACTICES}](PRACTICES.md)：{summary}']
    if current:
        lines += ['', f'当前票 [{current}](../{pending[current]})']
    for heading, rows in [('下一步', steps), ('现行授权', approvals), ('暂停', paused)]:
        if rows:
            lines += ['', f'## {heading}', '', *(f'- {line}' for line in rows)]
    lines += ['', f'<!-- junqi-next: {current or "END"} -->']
    if len(lines) > 60:
        raise ValueError('generated CONTINUE exceeds 60 lines')
    receipt = f'docs/REPORTS/{current}.md' if current else None
    progress = dict(current=current, status='open' if current else 'idle', receipt=receipt,
                    next=steps, main=main)
    return {CONTINUE: '\n'.join(lines) + '\n', PROGRESS: json.dumps(progress, ensure_ascii=False, indent=2) + '\n'}


def write_text(path, content):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content.encode('utf-8'))
        scratch = Path(tmp.name)
    try:
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--write', action='store_true')
    mode.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        for name, content in render(ROOT).items():
            path = ROOT / name
            if args.write:
                write_text(path, content)
            elif not path.is_file() or path.read_text(encoding='utf-8') != content:
                parser.exit(1, f'Forward state is stale: {name}\n')
    except (OSError, KeyError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'FORWARD STATE ERROR: {exc}\n')


if __name__ == '__main__':
    main()

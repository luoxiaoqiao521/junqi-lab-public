"""Approved items must be enforced in code (ops/approved.json).

usage: python tools/approved.py verify          run every enforced_by check; list pending items and their age
       python tools/approved.py ready ID        exit 1 if a direction has no finish test (used by tools/plan.py)
       python tools/approved.py finish ID       run its finish tests; only if all pass is the item marked done
       python tools/approved.py overdue         exit 1 if a pending item is past due (used by tools/plan.py)
       python tools/approved.py hook            pre-commit: a staged decisions.md approval needs a staged approved.json
       python tools/approved.py linecap FILE N  exit 1 if FILE has more than N lines
       python tools/approved.py selftest-hook   prove the hook rejects an approval without a register row
A direction (pending) names done_when: commands that fail now and pass only once the running code does it. Without them no compute may be
spent on it, and nobody can call it done by hand (user 2026-12-22: agreed directions kept ending as text).
Each enforced item must carry at least one check expected to fail on bad input (prove-by-breaking); guard.py --test
and plan/promote refusals count because they contain rejected cases.
"""
import datetime
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from safe_file import write_json

ROOT = Path(__file__).resolve().parent.parent
REG = ROOT / 'ops/approved.json'
APPROVAL = re.compile(r'采纳|裁定|accepted|ruling', re.I)
NEGATIVE_OK = {'RL1-privacy', 'RULES-DJ', 'NET-scope', 'STAT-noise-controls', 'C1-plan-gate', 'C2-overrun', 'P1-anchor', 'R3a-approval-row'}  # checks with built-in rejected cases


def items():
    return json.loads(REG.read_text(encoding='utf-8'))['items']


def run(cmd):
    # cmd.exe cannot start an executable written with forward slashes; make the first token an absolute path
    head, _, rest = cmd.partition(' ')
    if '/' in head and (ROOT / head).exists():
        cmd = f'"{(ROOT / head).resolve()}" {rest}'
    return subprocess.run(cmd, shell=True, cwd=str(ROOT), capture_output=True, text=True, timeout=600).returncode == 0


def run_all(commands):
    """{command: exit 0?}. Each distinct command once; commands of the same script in order (promote.py writes a cache), others side by side."""
    lanes = {}
    for c in dict.fromkeys(commands):
        script = re.search(r'[\w./-]+\.py\b', c)
        lanes.setdefault(script.group() if script and ' -c ' not in c else c, []).append(c)
    with ThreadPoolExecutor(8) as pool:
        return {c: ok for lane in pool.map(lambda lane: [(c, run(c)) for c in lane], lanes.values()) for c, ok in lane}


def verify():
    bad = 0
    today = datetime.date.today()
    done = run_all(c['cmd'] for it in items() if it['status'] == 'enforced' for c in it.get('enforced_by', []))
    for it in items():
        if it['status'] == 'enforced':
            checks = it.get('enforced_by', [])
            if not any(c['expect'] == 'fail' for c in checks) and it['id'] not in NEGATIVE_OK:
                print(f'NO NEGATIVE CASE {it["id"]}: add a check that must fail on bad input')
                bad += 1
            for c in checks:
                ok = done[c['cmd']] == (c['expect'] == 'pass')
                if not ok:
                    print(f'CHECK FAILED {it["id"]}: expected {c["expect"]}: {c["cmd"][:120]}')
                    bad += 1
        elif it['status'] == 'pending':
            due = datetime.date.fromisoformat(it['due'])
            print(f'PENDING {it["id"]} due {it["due"]}' + (' OVERDUE' if due < today else '') + ('' if it.get('done_when') else ' - NO FINISH TEST: no compute until it has one'))
        elif it['status'] == 'done':
            if not it.get('finished'):
                print(f'DONE WITHOUT PROOF {it["id"]}: use approved.py finish {it["id"]}')
                bad += 1
        elif it['status'] == 'judgment' and not it.get('reason'):
            print(f'JUDGMENT WITHOUT REASON {it["id"]}')
            bad += 1
    print('approved items: ' + ('all checks pass' if not bad else f'{bad} problem(s)'))
    return 1 if bad else 0


def find(pid):
    return next((it for it in items() if it['id'] == pid), None)


def ready(pid):
    it = find(pid)
    if not it:
        print(f'{pid} is not in ops/approved.json')
        return 1
    if it['status'] == 'pending' and not it.get('done_when'):
        print(f'{pid} has no finish test (done_when): write the check that fails now and passes when it is built')
        return 1
    return 0


def finish(pid):
    it = find(pid)
    if not it or not it.get('done_when'):
        return ready(pid) or 1
    left = [c for c in it['done_when'] if not run(c)]
    for c in left:
        print(f'NOT DONE {pid}: {c}')
    if left:
        return 1
    d = json.loads(REG.read_text(encoding='utf-8'))
    for x in d['items']:
        if x['id'] == pid:
            x.update(status='done', finished=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    write_json(REG, d)
    print(f'DONE {pid}')
    return 0


def overdue():
    today = datetime.date.today()
    late = [it['id'] for it in items() if it['status'] == 'pending' and datetime.date.fromisoformat(it['due']) < today]
    if late:
        print('overdue approved items: ' + ', '.join(late))
    return 1 if late else 0


def hook_check(diff_decisions, staged_files):
    added = [line[1:] for line in diff_decisions.splitlines() if line.startswith('+') and not line.startswith('+++')]
    if any(APPROVAL.search(line) for line in added) and 'ops/approved.json' not in staged_files:
        return 'decisions.md adds an approval/ruling but ops/approved.json is not staged: add or update its row'
    return None


def hook():
    staged = subprocess.run(['git', 'diff', '--cached', '--name-only'], cwd=str(ROOT), capture_output=True, text=True).stdout.split()
    if 'docs/decisions.md' not in staged:
        return 0
    diff = subprocess.run(['git', 'diff', '--cached', '--', 'docs/decisions.md'], cwd=str(ROOT), capture_output=True,
                          text=True, encoding='utf-8', errors='replace').stdout
    msg = hook_check(diff, staged)
    if msg:
        print('PRE-COMMIT: ' + msg)
        return 1
    return 0


def selftest_hook():
    bad = hook_check('+- 2026-12-20 用户裁定：x', ['docs/decisions.md'])
    good = hook_check('+- 2026-12-20 用户裁定：x', ['docs/decisions.md', 'ops/approved.json'])
    plain = hook_check('+- 2026-12-20 run finished', ['docs/decisions.md'])
    return 0 if bad and not good and not plain else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    if a == ['verify']:
        sys.exit(verify())
    if a == ['overdue']:
        sys.exit(overdue())
    if a[:1] == ['ready'] and len(a) == 2:
        sys.exit(ready(a[1]))
    if a[:1] == ['finish'] and len(a) == 2:
        sys.exit(finish(a[1]))
    if a == ['hook']:
        sys.exit(hook())
    if a[:1] == ['linecap'] and len(a) == 3:
        sys.exit(1 if len((ROOT / a[1]).read_text(encoding='utf-8').splitlines()) > int(a[2]) else 0)
    if a == ['hooks-installed']:
        hooks = ROOT / '.git/hooks'
        sys.exit(0 if all((hooks / h).is_file() and 'tools/' in (hooks / h).read_text() for h in ('pre-commit', 'pre-push')) else 1)
    if a == ['selftest-hook']:
        sys.exit(selftest_hook())
    sys.exit(__doc__)

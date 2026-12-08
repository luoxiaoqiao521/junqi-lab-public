"""Generate the repository handoff snapshot from local authority and live probes."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from integration import AUDIT_BASELINE, AUDIT_POLICIES, decision_audit
from frozen_gates import CERTIFIED_BASELINE, EVIDENCE_BASELINE, PLY_BASELINE, digest, observed_golden
from task_scope import TASK_DIR, load_task


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = 'ops/state.json'
SNAPSHOT = ROOT / SNAPSHOT_PATH
C_SERIES_BASE = '5d1af96b172b59ad0e9fef9282d81bbc54d37f4d'
PANEL_SEEDS = {
    'iteration_panel_seeds_sha256': ('ops/iteration-panel-seeds.json',
        '46742a9974fce134615db7e180d7e908a3098cbba53418e8198bc835c735d92a'),
    'promotion_panel_seeds_sha256': ('ops/promotion-panel-seeds.json',
        'aa4a5df9a69f60fb23039c5da913ba6523216db507d8a660fd546d7fc4b0379d'),
}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT).decode('utf-8').rstrip('\n')


def main_sha_matches(recorded, main):
    if not isinstance(recorded, str) or len(recorded) != len(main):
        return False
    if not re.fullmatch(r'[0-9a-f]+', recorded):
        return False
    if recorded == main:
        return True
    object_type = subprocess.run(['git', 'cat-file', '-t', recorded], cwd=ROOT, capture_output=True)
    if object_type.returncode != 0 or object_type.stdout.strip() != b'commit':
        return False
    ancestor = subprocess.run(['git', 'merge-base', '--is-ancestor', recorded, main],
                              cwd=ROOT, capture_output=True)
    if ancestor.returncode != 0:
        return False
    commits = git('rev-list', f'{recorded}..{main}').splitlines()
    for commit in commits:
        paths = git('diff-tree', '--no-commit-id', '--name-only', '--no-renames',
                    '-r', '-m', '-z', commit).split('\0')
        if set(filter(None, paths)) != {SNAPSHOT_PATH}:
            return False
    return bool(commits)


def merged_tickets(main):
    """Read scoped tickets accepted on main since the C-series baseline."""
    merged = {}
    for revision in git('log', '--first-parent', '--merges', '--reverse',
                        '--format=%H', main).splitlines():
        scope_paths = ('ops/task.json', TASK_DIR)
        side = git('log', '--reverse', '--format=%H', f'{revision}^1..{revision}^2',
                   f'^{C_SERIES_BASE}', '--', *scope_paths)
        for commit in side.splitlines():
            paths = git('diff-tree', '--no-commit-id', '--name-only', '--no-renames',
                        '--diff-filter=AM', '-r', commit, '--', *scope_paths)
            for path in paths.splitlines():
                if path.endswith('.json'):
                    task = json.loads(git('show', f'{commit}:{path}').lstrip('\ufeff'))
                    merged.setdefault(task['id'], revision[:7])
    return merged


def p0_queue():
    backlog = (ROOT / 'docs/BACKLOG.md').read_text(encoding='utf-8')
    section = re.search(r'^## 1\. P0[^\n]*\n(.*?)(?=^## |\Z)', backlog, re.M | re.S)
    queue = re.findall(r'^### (P0-\d+) ', section.group(1), re.M) if section else []
    if not queue or len(queue) != len(set(queue)):
        raise ValueError('BACKLOG P0 queue is missing or has duplicate tickets')
    return queue


def frozen(expected, actual, bytes_match=True):
    return {'expected': expected, 'actual': actual,
            'match': expected == actual and bytes_match}


def panel_seed_checks():
    return {key: frozen(expected, digest((ROOT / path).read_bytes()))
            for key, (path, expected) in PANEL_SEEDS.items()}


def frozen_checks():
    golden = (ROOT / 'tests/golden_seed42.sha256').read_text(encoding='ascii').strip()
    outputs = {policy: decision_audit(policy) for policy in AUDIT_POLICIES}
    audit = b''.join(outputs.values())
    evidence = decision_audit('flag-route-evidence')
    certified = decision_audit('flag-route-certified')
    plies = {policy: json.loads(row)['plies'] for policy, row in
             [('flag-route', outputs['flag-route']), ('flag-route-evidence', evidence)]}
    audit_base = AUDIT_BASELINE.read_bytes()
    evidence_base = EVIDENCE_BASELINE.read_bytes()
    certified_base = CERTIFIED_BASELINE.read_bytes()
    checks = {
        'golden_seed42_sha256': frozen(golden, observed_golden()),
        'c1_audit_sha256': frozen(digest(audit_base), digest(audit), audit_base == audit),
        'c2_no_prior_audit_sha256': frozen(digest(evidence_base), digest(evidence),
                                          evidence_base == evidence),
        'p0_3b_certified_audit_sha256': frozen(digest(certified_base), digest(certified),
                                              certified_base == certified),
        'c5_four_dark_plies': frozen(PLY_BASELINE, plies),
        **panel_seed_checks(),
    }
    return checks


def build_snapshot(ticket=None):
    main = git('rev-parse', 'refs/heads/main')
    task = load_task(ROOT, ticket)
    progress = json.loads((ROOT / 'ops/progress.json').read_bytes())
    return {
        'main_sha': main,
        'merged_tickets': merged_tickets(main),
        'current': {'ticket': task['id'], 'branch': git('branch', '--show-current') or '(detached)',
                    'baseline': git('rev-parse', task['baseline'] + '^{commit}')},
        'progress_checkpoint': {'ticket': progress['current'], 'status': progress['status'],
                                'receipt': progress['receipt']},
        'p0_queue': p0_queue(),
        'frozen': frozen_checks(),
    }


def write_snapshot(data):
    with TemporaryDirectory(prefix='.state-', dir=SNAPSHOT.parent) as folder:
        temporary = Path(folder) / SNAPSHOT.name
        temporary.write_bytes(data)
        temporary.replace(SNAPSHOT)


def encode_snapshot(state):
    return json.dumps(state, ensure_ascii=False, indent=2) + '\n'


def check_snapshot(state):
    content = SNAPSHOT.read_text(encoding='utf-8')
    saved = json.loads(content)
    recorded = saved.get('main_sha') if isinstance(saved, dict) else None
    if (not main_sha_matches(recorded, state['main_sha'])
            or content != encode_snapshot({**state, 'main_sha': recorded})):
        raise ValueError('ops/state.json is stale; run python -B tools/state.py --write after checking inputs')


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true', help='refresh ops/state.json')
    mode.add_argument('--check', action='store_true', help='verify ops/state.json (default)')
    parser.add_argument('--ticket')
    args = parser.parse_args()
    try:
        state = build_snapshot(args.ticket)
        failed = {key: value for key, value in state['frozen'].items() if not value['match']}
        if failed:
            raise ValueError('frozen comparison failed: ' + json.dumps(failed, ensure_ascii=False))
        if args.write:
            data = encode_snapshot(state).encode('utf-8')
            write_snapshot(data)
            print(f'WROTE ops/state.json ({len(data)} bytes)')
        else:
            check_snapshot(state)
            print('PASS ops/state.json, all frozen comparisons match')
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'STATE ERROR: {error}\n')


if __name__ == '__main__':
    main()

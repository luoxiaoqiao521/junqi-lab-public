"""Verify the OPS1 protocol after building the current worktree."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from shutil import copy2
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))

from frozen_gates import AUDIT_BASELINE, frozen_gates
from task_scope import load_task
from worktree_assets import MANIFEST, file_hash, provision


TICKET = 'ops1-token-lean-protocol'
PROTECTED = ('docs/decisions.md', 'docs/BACKLOG.md', 'ops/CONTINUE.md', 'ops/state.json')
TARGETS = {
    'core_smoke', 'mvp_core', 'decision_tie_audit', 'c2_evidence_tests', 'full_information_bench',
    'full_information_endgame_bench', 'c5b_review_fixtures', 'p0_3_conversion',
    'p0_3b_certified_win', 'junqi',
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def command(args, *, cwd=ROOT, env=None):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True,
                          encoding='utf-8', errors='replace')


def scope_fixture(root):
    def git(*args):
        result = command(['git', '-c', 'user.name=OPS1 Fixture',
                          '-c', 'user.email=ops1@example.invalid',
                          '-c', 'commit.gpgSign=false', *args], cwd=root)
        require(result.returncode == 0, result.stderr)
        return result.stdout.strip()

    def scope(name, *args):
        env = {key: value for key, value in os.environ.items() if key != 'JUNQI_TICKET'}
        return command([sys.executable, '-B', root / 'tools/check_scope.py',
                        '--ticket', name, *args], cwd=root, env=env)

    git('init', '-q')
    for path in PROTECTED:
        tracked = root / path
        tracked.parent.mkdir(parents=True, exist_ok=True)
        tracked.write_text('original\n')
    git('add', '--', *PROTECTED)
    git('commit', '-qm', 'scope baseline')
    baseline = git('rev-parse', 'HEAD')
    for path in ('tools/check_scope.py', 'tools/task_scope.py'):
        (root / 'tools').mkdir(exist_ok=True)
        copy2(ROOT / path, root / path)
    (root / 'ops/tasks').mkdir()

    def write_task(name, allowed):
        (root / f'ops/tasks/{name}.json').write_text(json.dumps(
            {'id': name, 'baseline': baseline, 'allowed': allowed}), encoding='utf-8')

    write_task('wide', ['docs', 'ops', 'tools'])
    write_task('narrow', ['ops', 'tools'])
    require(scope('wide').returncode == scope('narrow').returncode == 0, 'valid scope failed')
    probe = root / 'docs/probe.md'
    probe.write_text('fixture\n')
    require(scope('wide').returncode == 0 and scope('narrow').returncode == 1,
            'ticket selection did not change allowed paths')
    git('add', '--', 'docs/probe.md')
    require(scope('narrow', '--head', 'HEAD').returncode == 0,
            'committed scope inspected the current index or untracked files')
    git('commit', '-qm', 'out-of-scope probe')
    require(scope('narrow', '--head', 'HEAD').returncode == 1,
            'committed scope admitted an out-of-scope path')
    for path in PROTECTED:
        write_task('explicit', ['docs', 'ops', 'tools', path])
        rejected = scope('explicit')
        require(rejected.returncode == 1 and 'Protected path explicitly' in rejected.stderr,
                f'explicit declaration did not reject {path}')
        (root / path).write_text('changed\n')
        rejected = scope('wide')
        require(rejected.returncode == 1 and path in rejected.stderr, f'broad scope admitted {path}')
        (root / path).write_text('original\n')
    return {'protected_files': len(PROTECTED), 'negative_cases': 2 * len(PROTECTED)}


def ticket_gate(scratch):
    task = load_task(ROOT, TICKET)
    require(not (ROOT / 'ops/task.json').exists(), 'legacy live task file still exists')
    result = command([sys.executable, '-B', ROOT / 'tools/check_scope.py', '--ticket', TICKET,
                      '--head', '455247c'])
    require(result.returncode == 0, result.stdout + result.stderr)
    state = command([sys.executable, '-B', ROOT / 'tests/state_gate_test.py'])
    require(state.returncode == 0, state.stderr)
    return {'ticket': task['id'], 'baseline': task['baseline']}


def build_gate(scratch):
    definitions = {path.stem: path.read_text(encoding='utf-8').strip()
                   for path in (ROOT / 'tools/build_targets').glob('*.target')}
    require(TARGETS <= definitions.keys(), 'legacy build target missing')
    for name, source in definitions.items():
        require((ROOT / source).is_file(), f'target source missing: {name}')
        require((ROOT / 'build' / f'{name}.exe').is_file(), f'build target missing: {name}')
    return {'legacy_targets': len(TARGETS), 'definitions': len(definitions)}


def frozen_gate(scratch):
    results = frozen_gates()
    require(all(result['pass'] for result in results.values()), json.dumps(results))
    bad = scratch / 'bad-c1.jsonl'
    raw = AUDIT_BASELINE.read_bytes()
    bad.write_bytes(raw.replace(b'"games":60', b'"games":61', 1))
    failures = [key for key, result in frozen_gates(c1_baseline=bad).items() if not result['pass']]
    require(failures == ['C1-baseline', 'C1-random'], f'wrong tamper verdict: {failures}')
    return {'checks': results, 'tamper_rejected': failures}


def reject_write(path):
    require(not (path.stat().st_mode & stat.S_IWRITE), 'read-only attribute missing')
    try:
        with path.open('r+b'):
            raise AssertionError('a writable handle opened on a read-only asset')
    except PermissionError:
        return


def v3_game(scratch):
    import arena_runner as arena
    from serial_public_teacher_replies import PLAYER

    def player(name, engine, sdk_player):
        if name == 'v3':
            code = ("import runpy,sys; src=runpy.run_path(sys.argv[1]); "
                    "src['run'](sys.stdin,sys.stdout,use_clock=False)")
            return [sys.executable, '-I', '-B', '-c', code, str(PLAYER)]
        return original(name, engine, sdk_player)

    original = arena.player_command
    roster = ('flag-route', 'v3', 'flag-route', 'v3')
    start = perf_counter()
    with patch.object(arena, 'player_command', player):
        game = arena.run_match(ROOT / 'build/junqi.exe', roster, 42, scratch / 'arena')
    require(game['result']['kind'] == 'natural', f'unsettled v3 game: {game["result"]}')
    require(game['match_end_acknowledged_by_exit'] == [0, 1, 2, 3], 'player exit handshake failed')
    require(all(game['decisions']), 'all four seats must have played')
    return {'seed': 42, 'roster': roster, 'result': game['result'], 'plies': len(game['events']),
            'decisions': game['decisions'], 'seconds': round(perf_counter() - start, 3),
            'events_sha256': sha256(json.dumps(game['events']).encode('utf-8')).hexdigest()}


def assets_gate(scratch, worktree_game):
    manifest = json.loads(MANIFEST.read_bytes())
    target = scratch / 'assets'
    details = provision(ROOT, target, manifest)
    try:
        require(provision(ROOT, target, manifest) == details, 'copy retry changed evidence')
        for relative, expected in manifest.items():
            asset = target / relative
            reject_write(asset)
            require(file_hash(asset) == file_hash(ROOT / relative) == expected, 'asset SHA-256 mismatch')
        next_path = target / next(iter(manifest))
        next_path.chmod(stat.S_IWRITE)
        next_path.write_bytes(b'conflict')
        try:
            provision(ROOT, target, manifest)
        except ValueError as error:
            require('Existing destination conflicts' in str(error), str(error))
            require(next_path.read_bytes() == b'conflict', 'copy overwrote a conflict')
        else:
            raise AssertionError('copy accepted a conflicting destination')
    finally:
        for relative in manifest:
            (target / relative).chmod(stat.S_IWRITE)
    if worktree_game:
        for relative in manifest:
            reject_write(ROOT / relative)
        details['game'] = v3_game(scratch)
    details['write_denied'] = len(manifest)
    details['conflict_preserved'] = True
    details['sha256'] = {key: value for key, value in manifest.items()
                         if key.endswith(('grandmaster_v3.py', 'book.bin'))}
    return details


def dispatch_gate(scratch):
    blocks = re.findall(r'```text\n(.*?)\n```',
                        (ROOT / 'docs/DISPATCH_TEMPLATE.md').read_text(encoding='utf-8'), re.S)
    require(len(blocks) == 2, 'expected dispatch and reply templates')
    dispatch, reply = (block.splitlines() for block in blocks)
    require(len(dispatch) <= 5 and dispatch[-1] == '按格式 R 汇报', 'dispatch format')
    labels = ('结论', '门槛', '关键数', '与票的偏差', '待决问题')
    require(len(reply) <= 15 and all(any(line.startswith(label) for line in reply) for label in labels),
            'reply format')
    return {'dispatch_lines': len(dispatch), 'reply_lines': len(reply)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--worktree-game', action='store_true', help='also verify attached assets and play v3')
    args = parser.parse_args()
    gates = {}
    for name, verify in [('per_ticket', ticket_gate), ('protected_paths', scope_fixture),
                         ('build_discovery', build_gate), ('frozen_gates', frozen_gate),
                         ('worktree_assets', lambda path: assets_gate(path, args.worktree_game)),
                         ('dispatch_format', dispatch_gate)]:
        start = perf_counter()
        try:
            with TemporaryDirectory(prefix='junqi-ops1-') as folder:
                gates[name] = {'pass': True, **verify(Path(folder))}
        except (AssertionError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            gates[name] = {'pass': False, 'error': str(error)}
        gates[name]['seconds'] = round(perf_counter() - start, 3)
    print(json.dumps({'gates': gates}, ensure_ascii=True))
    return 0 if all(result['pass'] for result in gates.values()) else 1


if __name__ == '__main__':
    sys.exit(main())

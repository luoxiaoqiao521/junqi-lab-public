"""Synthetic merge, CPU lock and ticket lint gates."""
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import cpu_lock
import merge_ticket as merge
import ticket_lint as lint


TICKET = 'mrg-fixture'
BRANCH = 'refs/heads/codex/' + TICKET
TASK = Path('ops/tasks') / f'{TICKET}.json'


def write(root, relative, contents):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(contents, encoding='utf-8')
    return target


def git(root, *args):
    return merge.git(root, *args)


def commit(root, message):
    git(root, 'add', '.')
    git(root, 'commit', '-m', message)
    return git(root, 'rev-parse', 'HEAD')


def stops(action, expected):
    try:
        action()
    except ValueError as error:
        assert expected in str(error), str(error)
    else:
        raise AssertionError(f'Expected refusal: {expected}')


def merges(folder):
    main = folder / 'git main'
    main.mkdir()
    git(main, 'init', '-b', 'main')
    git(main, 'config', 'user.name', 'MRG Fixture')
    git(main, 'config', 'user.email', 'mrg@example.invalid')
    write(main, '.gitignore', '/build/\n/data/\n')
    write(main, 'sim/decision.h', 'struct SimulationPolicy {};\n')
    (main / 'tools').mkdir()
    shutil.copy2(ROOT / 'tools/complexity.py', main / 'tools/complexity.py')
    metrics = json.loads(subprocess.check_output([
        sys.executable, '-c', 'import json, complexity; print(json.dumps(complexity.metrics()))'
    ], cwd=main / 'tools', text=True))
    write(main, merge.COMPLEXITY, json.dumps(dict(metrics=metrics, history=[])))
    write(main, TASK, json.dumps(dict(id=TICKET, complexity_allowance={'tools_files': 1, 'tools_lines': 2})))
    base = commit(main, 'base')
    source = folder / 'ticket worktree'
    git(main, 'worktree', 'add', '-b', BRANCH.removeprefix('refs/heads/'), str(source))
    write(source, 'tools/example.py', 'print("fixture")\n')
    head = commit(source, 'ticket')
    log = write(folder, 'check.txt', f'CHECK HEAD {head}\nPASS task scope {TICKET}; changed paths=1\n'
                                   'CHECK PASS elapsed_seconds=1.0\n')
    args = Namespace(ticket=TICKET, expect_main=base, check_log=log, confirm_worker_finished=False)
    verdict = 'live'
    listing_calls = []
    original_run = merge.run

    def run(root, *argv, check=True):
        if argv[1:3] != ('orchestration', 'worker-list'):
            return original_run(root, *argv, check=check)
        listing_calls.append(argv)
        paged = '--cursor' in argv
        listing = {'result': {'scope': {'source': 'all'},
                   'page': {'hasMore': not paged, 'nextCursor': 'page-2'},
                   'workers': [{'projection': {'workspace': {'id': f'fixture::{source}'},
                                               'liveness': {'verdict': verdict}}}] if paged else []}}
        return subprocess.CompletedProcess(argv, 0, json.dumps(listing), '')

    with patch.object(merge.shutil, 'which', return_value='muyu'), patch.object(merge, 'run', run):
        stops(lambda: merge.merge(main, args), 'live worker')
        assert listing_calls[-1][-2:] == ('--cursor', 'page-2')
        assert git(main, 'rev-parse', BRANCH) == head
        verdict = 'unverifiable'
        stops(lambda: merge.merge(main, args), 'Worker status unavailable')
        args.confirm_worker_finished = True
        verdict = 'live'
        stops(lambda: merge.merge(main, args), 'live worker')
        args.confirm_worker_finished = False
        verdict = 'exited'

        merge_and_retry(folder, main, source, args, head)
    return main, base


def merge_and_retry(folder, main, source, args, head):
    write(main, 'other.txt', 'main moved\n')
    newer = commit(main, 'external')
    stops(lambda: merge.merge(main, args), 'main moved')
    args.expect_main = newer
    stops(lambda: merge.merge(main, args), 'lacks main')
    assert git(main, 'rev-parse', BRANCH) == head and source.is_dir()
    git(source, 'rebase', 'main')
    stops(lambda: merge.merge(main, args), 'does not certify')
    head = git(source, 'rev-parse', 'HEAD')
    write(folder, 'check.txt', f'CHECK HEAD {head}\nPASS task scope {TICKET}; changed paths=1\n'
                               'CHECK PASS elapsed_seconds=1.0\n')
    modified = prepare_artifacts(main, source)
    run = merge.run

    def reject_accept_commit(root, *argv, check=True):
        if argv[:3] == ('git', 'commit', '--only'):
            raise subprocess.CalledProcessError(1, argv)
        return run(root, *argv, check=check)

    with patch.object(merge, 'run', reject_accept_commit):
        try:
            merge.merge(main, args)
        except subprocess.CalledProcessError as error:
            assert error.cmd[:3] == ('git', 'commit', '--only')
        else:
            raise AssertionError('complexity commit failure did not stop merge')
    assert git(main, 'rev-parse', 'HEAD') == head
    assert git(main, 'status', '--porcelain', '--untracked-files=no') == ''
    args.expect_main = head
    ancestor = merge.containing

    def deny_cleanup(root, earlier, later):
        if earlier == BRANCH:
            return False
        return ancestor(root, earlier, later)

    output = io.StringIO()
    with patch.object(merge, 'containing', deny_cleanup), redirect_stdout(output):
        stops(lambda: merge.merge(main, args), 'Cleanup refused')
    assert git(main, 'rev-parse', BRANCH) == head and source.is_dir()
    verify_artifacts(main, source, head, modified, output.getvalue())
    assert git(main, 'log', '-1', '--pretty=%s') == f'Accept {TICKET} complexity'
    accepted = git(main, 'rev-parse', 'HEAD')
    args.expect_main = accepted
    write(source, 'untracked.txt', 'prevent worktree removal\n')
    merge.merge(main, args)
    assert source.is_dir() and git(main, 'rev-parse', BRANCH) == head
    (source / 'untracked.txt').unlink()
    merge.merge(main, args)
    assert not source.exists() and BRANCH not in git(main, 'branch', '--format=%(refname)')
    merge.merge(main, args)
    assert git(main, 'rev-parse', 'HEAD') == accepted
    assert len(json.loads((main / merge.COMPLEXITY).read_text())['history']) == 1


def prepare_artifacts(main, source):
    write(source, 'build/new/proof.txt', 'build\n')
    write(main, 'build/existing/kept.txt', 'main\n')
    write(source, 'build/existing/kept.txt', 'source\n')
    common = write(main, 'build/existing/common.txt', 'same\n')
    write(source, 'build/existing/common.txt', 'same\n')
    write(source, 'build/existing/nested/new.txt', 'added\n')
    write(source, 'data/derived/new/proof.txt', 'local\n')
    return common.stat().st_mtime_ns


def verify_artifacts(main, source, head, modified, output):
    assert (main / 'build/new/proof.txt').read_text() == 'build\n'
    assert (main / 'data/derived/new/proof.txt').read_text() == 'local\n'
    assert (main / 'build/existing/kept.txt').read_text() == 'main\n'
    assert (main / 'build/existing/common.txt').stat().st_mtime_ns == modified
    assert (main / 'build/existing/nested/new.txt').read_text() == 'added\n'
    saved = main / f'build/existing.from-{head[:12]}'
    for relative in ('kept.txt', 'common.txt', 'nested/new.txt'):
        assert (saved / relative).read_bytes() == (source / 'build/existing' / relative).read_bytes()
    assert 'added=1 skipped=1 conflicts=1' in output
    assert 'conflict path sha256=' in output
    assert 'kept.txt' not in output


def holds(folder):
    log = folder / 'cpu_lock_holds.jsonl'
    out, err = io.StringIO(), io.StringIO()
    with patch.dict(cpu_lock.os.environ, {'JUNQI_CPU_LOCK_DIR': str(folder)}):
        for duration, code in ((2, 6), (1201, 0)):
            with (patch.object(sys, 'argv', ['cpu_lock.py', '--', sys.executable, '-c', f'raise SystemExit({code})']),
                  patch.object(cpu_lock.time, 'monotonic', side_effect=[50, 50 + duration]),
                  redirect_stderr(err)):
                try:
                    cpu_lock.main()
                except SystemExit as exit_code:
                    assert exit_code.code == code
            assert not (folder / 'cpu.lock').exists()
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        assert [row['seconds'] for row in rows] == [2, 1201]
        assert all(datetime.fromisoformat(row['end']) >= datetime.fromisoformat(row['start'])
                   and row['cwd'] and 0 < len(row['command']) <= 200 for row in rows)
        assert err.getvalue().count('warning') == 1 and '1201.0s' in err.getvalue()
        old = dict(rows[1], start='2000-01-01T00:00:00+00:00', end='2000-01-01T01:00:00+00:00')
        with log.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(old) + '\n')
        with patch.object(sys, 'argv', ['cpu_lock.py', '--report', '--days', '1']), redirect_stdout(out):
            cpu_lock.main()
        assert [json.loads(line) for line in out.getvalue().splitlines()] == [rows[1]]


def tickets(root, base):
    brief = 'docs/fixture.md'
    cases = [
        ('- evidence `sim/decision.h:1`', '', False, ''),
        ('1. evidence `sim/decision.h:1-1`', '\n## 结构变化\n- 冷热\n## 门的盲区\n- 边界', True, ''),
        ('- 原生打印 `build/fixture/output.json`', '', False, ''),
        ('- missing anchor', '', False, 'missing anchor'),
        ('- untracked `docs/fixture.md:1`', '', False, 'invalid baseline anchor'),
        ('- reversed `sim/decision.h:2-1`', '', False, 'invalid baseline anchor'),
        ('- out of range `sim/decision.h:2`', '', False, 'invalid baseline anchor'),
        ('- 原生打印', '', False, 'invalid baseline anchor'),
        ('- evidence `sim/decision.h:1`', '\n## 结构变化\n<!-- empty -->\n## 门的盲区\n', True, 'empty section'),
    ]
    for evidence, sections, behavior, expected in cases:
        write(root, TASK, json.dumps(dict(id=TICKET, baseline=base, brief=brief, behavior=behavior)))
        write(root, brief, f'# Synthetic ticket\n\n## 依据（核对）\n{evidence}\n{sections}\n')
        errors = lint.lint(root, TICKET)
        if expected:
            assert any(expected in error for error in errors), errors
        else:
            assert not errors, errors
    assert not lint.lint(ROOT, 'mrg-tools')


if __name__ == '__main__':
    with TemporaryDirectory(prefix='junqi-mrg-') as temporary:
        folder = Path(temporary).resolve()
        root, base = merges(folder)
        holds(folder)
        tickets(root, base)
    print(json.dumps({'gates': {'main_guard': True, 'worker_guard': True, 'ancestry': True,
                               'check_log': True, 'complexity': True, 'artifacts': True,
                               'cleanup': True, 'reentry': True, 'lock': True, 'ticket_lint': True},
                      'ticket_cases': {'positive': 3, 'negative': 6}}))

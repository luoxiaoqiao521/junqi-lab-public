"""PF1 regression scan, synthetic briefs and real local worktree provisioning."""

import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tests/inv')]
import brief_lint
import ticket_lint
import worktree_assets as assets

LAYOUTS = 'data/derived/layout-lib/layouts.txt'
HASH = 'cbe65b2796a5d9ca8ebf63333046b7e6c3468cc404f192a48be7886c79265346'


def scan():
    tasks = {}
    for folder in ('ops/tasks', 'archive/tasks'):
        for path in (ROOT / folder).glob('*.json'):
            task = json.loads(path.read_bytes())
            if task.get('brief'):
                tasks[Path(task['brief']).name] = task
    archived = sorted((ROOT / 'archive/tickets').glob('*.md'))
    live = sorted((ROOT / 'docs').glob('TICKET_*.md'))
    assert archived and live
    scoped = []
    for path in archived + live:
        task = tasks.get(path.name, {})
        text = path.read_text(encoding='utf-8-sig')
        content = ticket_lint.sections(text)
        base = task.get('baseline')
        errors = ticket_lint.preflight_errors(ROOT, base, text, content, task.get('brief_format') == 2)
        assert not errors, (path.name, errors)
        with patch.object(ticket_lint, 'pf1_baseline', return_value=True):
            if ticket_lint.preflight_errors(ROOT, base, text, content, True):
                scoped.append(path.stem)
    return dict(archived=len(archived), live=len(live), scoped=scoped,
                no_task=sum(p.name not in tasks for p in archived + live))


def check_config():
    config = json.loads(assets.MANIFEST.read_bytes())
    files = assets.asset_files(config)
    assert files[LAYOUTS] == HASH
    for change in ({'allowed_prefixes': ['data/derived/../raw']},
                   {'data/derived/layout-lib/../escape': HASH},
                   {'data/derived/layout-lib-extra/unknown': HASH}, {LAYOUTS: 'invalid'}):
        try:
            assets.asset_files(config | change)
        except ValueError:
            continue
        raise AssertionError('invalid asset configuration accepted')
    return files


def check_copies(target, files):
    command = [sys.executable, 'tools/worktree_assets.py', str(target)]
    report = json.loads(subprocess.check_output(command, cwd=ROOT))
    assert report['files'] == len(files) and report['sha256'] == files
    for name, digest in files.items():
        path = target / name
        assert not path.stat().st_mode & stat.S_IWRITE
        assert not path.samefile(ROOT / name) and assets.file_hash(path) == digest
    # Exercise the old flat-dict consumer's retry contract as well as the CLI.
    original = json.loads(assets.MANIFEST.read_bytes())
    assert assets.provision(ROOT, target, original) == report and original == files
    assert assets.provision(ROOT, target, original) == report
    copied = target / LAYOUTS
    copied.chmod(stat.S_IWRITE)
    copied.write_bytes(b'conflict')
    result = subprocess.run(command, cwd=ROOT, capture_output=True)
    assert result.returncode and b'Existing destination conflicts' in result.stderr
    assert copied.read_bytes() == b'conflict' and assets.file_hash(ROOT / LAYOUTS) == HASH
    return dict(files=len(files), layouts_sha256=files[LAYOUTS],
                manifest_sha256=files['data/derived/layout-lib/manifest.json'])


def scratch(files):
    work = ROOT / 'build/pf1'
    work.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=work) as temporary:
        target = Path(temporary) / 'assets'
        git = ['git', '-C', str(ROOT), 'worktree']
        subprocess.run(git + ['add', '-q', '--detach', '--no-checkout', str(target), 'HEAD'], check=True)
        try:
            (target / '.gitignore').write_bytes((ROOT / '.gitignore').read_bytes())
            return check_copies(target, files)
        finally:
            assert target.resolve().parent == Path(temporary).resolve() and target.resolve().is_relative_to(work)
            subprocess.run(git + ['remove', '--force', str(target)], check=True)


def main():
    start = perf_counter()
    cases = brief_lint.verify()
    briefs = scan()
    files = check_config()
    copies = scratch(files)
    print(json.dumps(dict(gates=dict(cases=True, briefs=True, registry=True, provision=True),
                          cases=cases, briefs=briefs, copies=copies, seconds=round(perf_counter() - start, 3))))


if __name__ == '__main__':
    main()

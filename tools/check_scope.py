"""Check tracked and untracked changes against one ticket's declared scope."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import PurePosixPath
import subprocess

from task_scope import ROOT, load_task


PROTECTED_FILES = {
    'docs/decisions.md', 'docs/backlog.md', 'ops/continue.md', 'ops/state.json',
}
PROTECTED_DIRS = ('data/raw', 'third_party')


def git(*args):
    output = subprocess.check_output(['git', *args], cwd=ROOT)
    return set(filter(None, output.decode('utf-8').split('\0')))


def covered(path, entries):
    return any(path == entry or path.startswith(entry + '/') for entry in entries)


def preexisting(task):
    paths = set(task.get('preexisting_untracked', []))
    if 'local_untracked_manifest' in task:
        manifest = task['local_untracked_manifest']
        path = (ROOT / manifest['path']).resolve()
        if not path.is_relative_to(ROOT / 'build'):
            raise ValueError('Preexisting untracked manifest must stay in local build')
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != manifest['sha256']:
            raise ValueError('Preexisting untracked manifest differs from the ticket')
        paths.update(raw.decode('utf-8').splitlines())
    return paths


def check(task, head=None):
    allowed = set()
    for entry in task['allowed']:
        path = entry.rstrip('/')
        normalized = PurePosixPath(path)
        if (not path or normalized.is_absolute() or normalized.as_posix() != path
                or path == '.' or '..' in normalized.parts or '\\' in path or ':' in path):
            raise ValueError(f'Invalid scope entry: {entry}')
        allowed.add(path)

    if any(path.casefold() in PROTECTED_FILES or
           covered(path.casefold(), PROTECTED_DIRS) for path in allowed):
        raise ValueError('Protected path explicitly admitted by ticket scope')

    baseline = task['baseline'] + '^{commit}'
    # Changes that already landed on main are not the ticket's: start from where the branch left main.
    tip = 'HEAD' if head is None else head
    fork = subprocess.run(['git', 'merge-base', 'main', tip], cwd=ROOT, capture_output=True, text=True)
    if fork.returncode == 0 and subprocess.run(['git', 'merge-base', '--is-ancestor', baseline, fork.stdout.strip()],
                                               cwd=ROOT).returncode == 0:
        baseline = fork.stdout.strip()
    if head is None:
        changed = git('diff', '--name-only', '--no-renames', '-z', baseline, '--')
        changed |= git('diff', '--cached', '--name-only', '--no-renames', '-z', baseline, '--')
        untracked = git('ls-files', '--others', '--exclude-standard', '-z')
    else:
        commit = git('rev-parse', '--verify', '--end-of-options', head + '^{commit}').pop().strip()
        changed = git('diff', '--name-only', '--no-renames', '-z', baseline, commit, '--')
        untracked = set()
    protected = sorted(path for path in changed | untracked
                       if path.casefold() in PROTECTED_FILES
                       or covered(path.casefold(), PROTECTED_DIRS))
    if protected:
        raise ValueError('Protected paths changed: ' + ', '.join(protected))
    if head is None:
        changed |= untracked - preexisting(task)
    bad = sorted(path for path in changed if not covered(path, allowed))
    if bad:
        raise ValueError('Out of task scope: ' + ', '.join(bad))
    return len(changed)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--ticket')
    parser.add_argument('--head', metavar='COMMIT', help='check only the committed tree at this revision')
    args = parser.parse_args()
    try:
        task = load_task(ROOT, args.ticket)
        count = check(task, args.head)
    except (OSError, KeyError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'SCOPE ERROR: {error}\n')
    print(f'PASS task scope {task["id"]}; changed paths={count}')


if __name__ == '__main__':
    main()

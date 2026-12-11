"""Fast-forward a checked ticket from main's checkout, then preserve local artifacts."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from task_scope import ROOT, load_task
from worktree_assets import file_hash


COMPLEXITY = 'ops/complexity.json'
CACHES = {'fast-check', 'venv-train'}
MAIN = 'refs/heads/main'


def run(root, *argv, check=True):
    return subprocess.run(argv, cwd=root, capture_output=True, encoding='utf-8',
                          errors='replace', check=check)


def git(root, *args):
    return run(root, 'git', *args).stdout.strip()


def containing(root, earlier, later):
    result = run(root, 'git', 'merge-base', '--is-ancestor', earlier, later, check=False)
    if result.returncode > 1:
        result.check_returncode()
    return result.returncode == 0


def worktrees(root):
    result = {}
    for record in run(root, 'git', 'worktree', 'list', '--porcelain', '-z').stdout.split('\0\0'):
        fields = dict(field.split(' ', 1) for field in record.split('\0') if ' ' in field)
        if 'branch' in fields:
            result[fields['branch']] = Path(fields['worktree']).resolve()
    return result


def require_idle(root, source, confirmed):
    executable = shutil.which('muyu') or os.environ.get('ORCA_CLI_COMMAND')
    cursor = None
    unknown = False
    try:
        while executable:
            page = ['--cursor', cursor] if cursor else []
            record = json.loads(run(root, executable, 'orchestration', 'worker-list',
                                    '--json', '--full', *page).stdout)['result']
            if record['scope']['source'] != 'all':
                unknown = True
            for worker in record['workers']:
                projection = worker['projection']
                workspace = projection['workspace']['id'].rsplit('::', 1)[-1]
                if Path(workspace).resolve() != source:
                    continue
                verdict = projection['liveness']['verdict']
                if verdict == 'live':
                    raise ValueError('A live worker owns the ticket worktree')
                if verdict != 'exited' and worker.get('terminalState') != 'released':
                    unknown = True
            if not record['page']['hasMore']:
                if not unknown:
                    return
                break
            cursor = record['page']['nextCursor']
            if not cursor:
                break
    except (OSError, KeyError, TypeError, json.JSONDecodeError, subprocess.CalledProcessError):
        pass
    if not confirmed:
        raise ValueError('Worker status unavailable for this worktree; verify externally and use '
                         '--confirm-worker-finished')


def verify_log(log, ticket, head):
    if log is None:
        raise ValueError('Pass --check-log from a full ticket check with CHECK HEAD <sha> in its log')
    lines = log.read_text(encoding='utf-8-sig').splitlines()
    if (lines[:1] != [f'CHECK HEAD {head}'] or
            not any(re.fullmatch(r'CHECK PASS elapsed_seconds=\d+(?:[.,]\d+)?', line) for line in lines) or
            not any(line.startswith(f'PASS task scope {ticket};') for line in lines) or
            any(line.startswith('FAST affected stages:') or
                line.startswith('CHECK EXIT ') and line != 'CHECK EXIT 0' for line in lines)):
        raise ValueError('Check log does not certify a full passing check for this ticket head')


def accepted(root, ticket):
    history = json.loads(git(root, 'show', f'{MAIN}:{COMPLEXITY}'))['history']
    return any(item['ticket'] == ticket for item in history)


def accept_complexity(root, ticket, head):
    if accepted(root, ticket):
        return head
    run(root, sys.executable, str(root / 'tools/complexity.py'), '--accept', ticket)
    if not git(root, 'status', '--porcelain', '--', COMPLEXITY):
        return head
    path = root / COMPLEXITY
    pending = path.read_bytes()
    try:
        git(root, 'commit', '--only', '-m', f'Accept {ticket} complexity', '--', COMPLEXITY)
    except subprocess.CalledProcessError:
        if (git(root, 'rev-parse', MAIN) == head and path.read_bytes() == pending and
                not git(root, 'diff', '--cached', '--name-only', '--', COMPLEXITY)):
            git(root, 'restore', '--worktree', '--', COMPLEXITY)
        raise
    return git(root, 'rev-parse', 'HEAD')


def check_links(directory, names):
    for name in names:
        path = Path(directory) / name
        if path.is_symlink() or path.is_junction():
            raise ValueError('Artifact directory contains a link')
    return []


def artifact_plan(source, target):
    added, skipped, conflicts = [], [], []

    def visit(relative):
        incoming, outgoing = source / relative, target / relative
        for path in (incoming, outgoing):
            check_links(path.parent, [path.name])
        if incoming.is_dir():
            if outgoing.exists() and not outgoing.is_dir():
                conflicts.append(relative)
            else:
                for child in sorted(incoming.iterdir()):
                    visit(relative / child.name)
        elif not incoming.is_file():
            raise ValueError('Artifact source contains a special file')
        elif not outgoing.exists():
            added.append(relative)
        elif outgoing.is_file() and file_hash(incoming) == file_hash(outgoing):
            skipped.append(relative)
        else:
            conflicts.append(relative)

    visit(Path('.'))
    return added, skipped, conflicts


def preserve_directory(root, source, target, staging):
    path = target.relative_to(root).as_posix() + '/'
    if run(root, 'git', 'check-ignore', '-q', '--', path, check=False).returncode:
        raise ValueError('Artifact destination must be ignored by Git')
    check_links(target.parent, [target.name])
    if target.exists():
        added, _, conflicts = artifact_plan(source, target)
        if added or conflicts:
            raise ValueError('Artifact conflict directory already exists with different contents')
        return
    staged = staging / 'artifact'
    shutil.copytree(source, staged, ignore=check_links)
    staged.rename(target)


def copy_artifacts(root, source, head):

    for relative in ('build', 'data/derived'):
        incoming = source / relative
        outgoing = root / relative
        for folder in (incoming, incoming.parent, outgoing, outgoing.parent):
            check_links(folder.parent, [folder.name])
        if not incoming.is_dir():
            continue
        for directory in sorted(incoming.iterdir()):
            if not directory.is_dir() or (relative == 'build' and directory.name in CACHES):
                continue  # worktree-local build caches are not artifacts
            target = outgoing / directory.name
            path = target.relative_to(root).as_posix() + '/'
            if run(root, 'git', 'check-ignore', '-q', '--', path, check=False).returncode:
                raise ValueError('Artifact destination must be ignored by Git')
            try:
                added, skipped, conflicts = artifact_plan(directory, target)
                if not added and not conflicts and target.is_dir():
                    print_artifacts(relative, path, added, skipped, conflicts, head)
                    continue
                outgoing.mkdir(parents=True, exist_ok=True)
                with TemporaryDirectory(prefix='.merge-', dir=outgoing) as staging:
                    stage = Path(staging)
                    if conflicts:
                        fallback = target.with_name(f'{target.name}.from-{head[:12]}')
                        preserve_directory(root, directory, fallback, stage)
                    if not target.exists():
                        preserve_directory(root, directory, target, stage)
                    else:
                        for relative_file in added:
                            destination = target / relative_file
                            destination.parent.mkdir(parents=True, exist_ok=True)
                            staged = stage / 'file'
                            shutil.copy2(directory / relative_file, staged)
                            if os.name == 'nt':
                                staged.rename(destination)
                            else:
                                os.link(staged, destination)
                                staged.unlink()
            except (OSError, shutil.Error):
                raise ValueError(f'Could not preserve a directory under {relative}/') from None
            print_artifacts(relative, path, added, skipped, conflicts, head)


def print_artifacts(relative, path, added, skipped, conflicts, head):
    # Artifact names may contain private replay identifiers.
    digest = sha256(path.encode()).hexdigest()
    print(f'{relative}/ directory sha256={digest} added={len(added)} '
          f'skipped={len(skipped)} conflicts={len(conflicts)}', flush=True)
    for conflict in conflicts:
        digest = sha256((path + conflict.as_posix()).encode()).hexdigest()
        print(f'  conflict path sha256={digest} preserved under .from-{head[:12]}', flush=True)


def cleanup(main, branch, head, expected, source, confirmed):
    if source:
        require_idle(main, source, confirmed)
    if (git(main, 'rev-parse', MAIN) != expected or git(main, 'rev-parse', branch) != head
            or not containing(main, branch, MAIN)):
        raise ValueError('Cleanup refused: refs changed or ticket is not an ancestor of main')
    if source:
        retained = any((source / path).exists() for path in ('data/raw', 'third_party'))
        if retained or run(main, 'git', 'worktree', 'remove', str(source), check=False).returncode:
            print('7 merge complete; worktree and branch retained. Review local files and '
                  'worktree status, remove the worktree manually, then rerun with the reviewed main SHA.')
            return False
    if branch in worktrees(main) or not containing(main, head, MAIN):
        raise ValueError('Branch deletion refused: ticket checked out or no longer contained in main')
    git(main, 'update-ref', '-d', branch, head)
    print('7 worktree and branch cleanup complete')
    return True


def archive_ticket(main, ticket):
    archive = main / 'tools/close_ticket.py'
    if not archive.is_file():
        return
    try:
        result = run(main, sys.executable, str(archive), ticket, '--verified-merge')
        print(result.stdout.rstrip())
        ledger = 'archive/ledger.jsonl'
        git(main, 'add', '-f', '--', ledger)
        if git(main, 'diff', '--cached', '--name-only', '--', ledger):
            git(main, 'commit', '-m', f'Archive {ticket}')
        print('8 ticket archive recorded')
    except (OSError, subprocess.CalledProcessError) as exc:
        details = getattr(exc, 'stderr', None) or str(exc)
        print(f'WARNING step 8 archive needs review: {details.strip()}', file=sys.stderr)


def merge(root, args):
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', args.ticket):
        raise ValueError('Invalid ticket ID')
    if not re.fullmatch(r'[0-9a-fA-F]{7,64}', args.expect_main):
        raise ValueError('--expect-main must be a commit SHA')
    expected = git(root, 'rev-parse', '--verify', args.expect_main + '^{commit}')
    if git(root, 'rev-parse', MAIN) != expected:
        raise ValueError('main moved; inspect git log before retrying')
    trees = worktrees(root)
    main = trees.get(MAIN)
    if main is None or git(main, 'status', '--porcelain', '--untracked-files=no'):
        raise ValueError('main needs a clean checkout for tracked files')
    print(f'1 main verified {expected}', flush=True)

    branch = 'refs/heads/codex/' + args.ticket
    source = trees.get(branch)
    ref = run(root, 'git', 'rev-parse', '--verify', branch, check=False)
    if ref.returncode and source is None and accepted(main, args.ticket):
        print('7 already merged, accepted and cleaned up')
        archive_ticket(main, args.ticket)
        return
    ref.check_returncode()
    head = ref.stdout.strip()
    if source is not None:
        require_idle(main, source, args.confirm_worker_finished)
    print('2 worker check passed', flush=True)

    merged = containing(main, head, expected)
    if not merged and not containing(main, expected, head):
        raise ValueError('Ticket branch lacks main; rebase before merging')
    if not merged or not accepted(main, args.ticket):
        verify_log(args.check_log, args.ticket, head)
    load_task(source if source and not merged else main, args.ticket)
    print(f'3 ancestry and check evidence passed for {head}', flush=True)

    if git(main, 'rev-parse', MAIN) != expected or git(main, 'rev-parse', branch) != head:
        raise ValueError('A merge ref moved during preflight; inspect git log')
    if not merged:
        git(main, 'merge', '--ff-only', head)
        expected = head
    print('4 fast-forward verified', flush=True)
    if git(main, 'rev-parse', MAIN) != expected:
        raise ValueError('main moved during merge; inspect git log')

    expected = accept_complexity(main, args.ticket, expected)
    print('5 complexity acceptance complete', flush=True)
    if source:
        copy_artifacts(main, source, head)
    print('6 artifact preservation complete', flush=True)

    if cleanup(main, branch, head, expected, source, args.confirm_worker_finished):
        archive_ticket(main, args.ticket)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ticket')
    parser.add_argument('--expect-main', required=True)
    parser.add_argument('--check-log', type=Path)
    parser.add_argument('--confirm-worker-finished', action='store_true')
    args = parser.parse_args()
    try:
        merge(ROOT, args)
    except subprocess.CalledProcessError as exc:
        parser.exit(1, f'MERGE STOP: {Path(exc.cmd[0]).name} exited {exc.returncode}; '
                    'see the last completed step\n')
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f'MERGE STOP: {exc}\n')


if __name__ == '__main__':
    main()

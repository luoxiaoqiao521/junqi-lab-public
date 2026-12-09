"""Archive a closed ticket's unreferenced artifacts and append a ledger entry."""

import argparse
import json
from pathlib import PurePosixPath
import re
import subprocess

from context_caps import closed_tickets, git, read_json, references
from task_scope import ROOT, TASK_DIR


ARCHIVE_DIRS = {TASK_DIR: 'archive/tasks', 'docs/REPORTS': 'archive/reports', 'docs': 'archive/tickets'}
LEDGER = 'archive/ledger.jsonl'


def plan_moves(root, ticket, refs):
    name = f'{TASK_DIR}/{ticket}.json'
    task_path = root / name
    if not task_path.is_file():
        task_path = root / 'archive/tasks' / f'{ticket}.json'
        if not task_path.is_file():
            raise ValueError(f'no task declaration for {ticket}')
    task = read_json(task_path)
    if task['id'] != ticket:
        raise ValueError('task id does not match filename')
    report = f'docs/REPORTS/{ticket}'
    paths = {name, task.get('brief', ''), report + '.md', report + '.status.json', *task['allowed']}
    for folder in (TASK_DIR, 'archive/tasks'):
        for other in (root / folder).glob('*.json'):
            if other.stem != ticket:
                paths.discard(read_json(other).get('brief', ''))
                paths.discard(f'docs/REPORTS/{other.stem}.md')
                paths.discard(f'docs/REPORTS/{other.stem}.status.json')
    moves, exemptions = {}, {}
    for path in sorted(paths):
        parts = PurePosixPath(path)
        if parts.is_absolute() or '..' in parts.parts or parts.as_posix() != path or ':' in path or '\\' in path:
            continue
        folder = next((key for key in ARCHIVE_DIRS if path.startswith(key + '/')), None)
        if folder is None or (folder == 'docs' and not path.startswith('docs/TICKET_')):
            continue
        if path.startswith(TASK_DIR + '/') and path != name or not (root / path).is_file():
            continue
        if path.casefold() in refs:
            exemptions[path] = refs[path.casefold()]
        else:
            target = ARCHIVE_DIRS[folder] + path[len(folder):]
            moves[path] = target
    return moves, exemptions


def apply_moves(root, moves, row=None):
    ledger = root / LEDGER
    if not ledger.parent.resolve().is_relative_to(root) or ledger.is_symlink():
        raise ValueError('unsafe archive ledger path')
    tracked = set(git(root, 'ls-files', '-z', '--', *moves).split('\0')) if moves else set()
    for source, target in moves.items():
        dst, src = root / target, root / source
        if (source not in tracked or src.is_symlink() or not src.resolve().is_relative_to(root)
                or dst.exists() or dst.is_symlink() or not dst.resolve().is_relative_to(root / 'archive')):
            raise ValueError(f'archive path unavailable: {source} -> {target}')
    moved = []
    try:
        for source, target in moves.items():
            (root / target).parent.mkdir(parents=True, exist_ok=True)
            git(root, 'mv', '--', source, target)
            moved.append((source, target))
        if row is not None:
            ledger.parent.mkdir(parents=True, exist_ok=True)
            with ledger.open('a', encoding='utf-8', newline='\n') as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    except (OSError, subprocess.CalledProcessError):
        for source, target in reversed(moved):
            git(root, 'mv', '--', target, source)
        raise


def archive(root, ticket, closed, refs, retire=False, gates='historical closure; check not rerun'):
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', ticket):
        raise ValueError('invalid ticket id')
    commit = closed.get(ticket)
    if retire and commit is None:
        commit = git(root, 'rev-parse', '--verify', f'refs/heads/codex/{ticket}^{{commit}}')
        gates = 'retired; merge gates not certified'
    elif not commit:
        raise ValueError(f'no closure evidence for {ticket}; use --retire for a stopped branch')
    commit = git(root, 'rev-parse', '--verify', f'{commit}^{{commit}}')
    moves, exemptions = plan_moves(root, ticket, refs)
    ledger = root / LEDGER
    prior = (json.loads(line) for line in ledger.read_text(encoding='utf-8').splitlines()) if ledger.is_file() else ()
    for path, sites in exemptions.items():
        print(f'Retained {path}: ' + ', '.join(f'{file}:{line}' for file, line in sites))
    if not moves and any(row['ticket'] == ticket for row in prior):
        return False
    row = dict(ticket=ticket, commit=commit, gates=gates, exemptions=exemptions, moves=moves)
    apply_moves(root, moves, row)
    print(f'Archived {ticket}: {len(moves)} moved, {len(exemptions)} retained')
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ticket')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--retire', action='store_true')
    mode.add_argument('--verified-merge', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        gates = 'full merge check passed' if args.verified_merge else 'historical closure; check not rerun'
        archive(ROOT, args.ticket, closed_tickets(ROOT), references(ROOT), args.retire, gates)
    except (OSError, KeyError, ValueError, TypeError, SyntaxError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'ARCHIVE ERROR: {exc}\n')


if __name__ == '__main__':
    main()

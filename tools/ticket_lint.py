"""Check one ticket brief against its declared baseline."""
import argparse
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

from task_scope import ROOT, load_task
from context_caps import constraints


HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*#*\s*$')
ITEM = re.compile(r'^\s*(?:[-+*]|\d+[.)])\s+')
ANCHOR = re.compile(r'(?<![\w/:.\\-])([\w./-]+):([1-9][0-9]*)(?:-([1-9][0-9]*))?\b(?!-\d)')
ARTIFACT = re.compile(r'(?<![\w./:])(?:[\w.-]+/)+[\w.-]+\b')


def sections(text):
    lines = re.sub(r'<!--.*?-->', lambda m: '\n' * m[0].count('\n'), text, flags=re.S).splitlines()
    headings = [(line, len(m[1]), re.split(r'[（(/／]', m[2], maxsplit=1)[0].strip())
                for line, value in enumerate(lines) if (m := HEADING.fullmatch(value))]
    result = {}
    for offset, (index, level, title) in enumerate(headings):
        end = next((i for i, depth, _ in headings[offset + 1:] if depth <= level), len(lines))
        result[title] = list(enumerate(lines[index + 1:end], start=index + 2))
    return result


def relative(path):
    parts = PurePosixPath(path)
    return not parts.is_absolute() and '..' not in parts.parts and parts.as_posix() == path


def valid_anchor(root, baseline, path, first, last):
    if not relative(path):
        return False
    blob = subprocess.run(['git', 'cat-file', 'blob', f'{baseline}:{path}'],
                          cwd=root, capture_output=True)
    return (blob.returncode == 0 and
            int(first) <= int(last or first) <= len(blob.stdout.splitlines()))


def constraint_errors(root, task, text):
    if not (root / 'ops/constraints.json').is_file():
        return []
    errors = []
    allowed = [PurePosixPath(path) for path in task.get('allowed', [])]
    for key, paths in constraints(root).items():
        if any(path.is_relative_to(prefix) or prefix.is_relative_to(path)
               for path in allowed for prefix in map(PurePosixPath, paths)):
            if not re.search(rf'(?<![\w-]){re.escape(key)}(?![\w-])', text):
                errors.append(f'missing constraint reference: {key}')
    return errors


def lint(root, ticket):
    task = load_task(root, ticket)
    brief = (root / task['brief']).resolve()
    if not brief.is_relative_to(root) or brief.is_relative_to(root / 'data'):
        raise ValueError('Brief must be a worktree file outside data/')
    baseline = subprocess.check_output(
        ['git', 'rev-parse', '--verify', '--end-of-options', task['baseline'] + '^{commit}'],
        cwd=root, text=True).strip()
    text = brief.read_text(encoding='utf-8-sig')
    content = sections(text)
    evidence = [(n, line) for n, line in content.get('依据', []) if ITEM.match(line)]
    errors = [] if evidence else ['missing evidence list in 依据']
    for number, line in evidence:
        if '原生打印' in line and any(relative(m[0]) for m in ARTIFACT.finditer(line)):
            continue
        anchors = [match.groups() for match in ANCHOR.finditer(line)]
        if not anchors or not all(valid_anchor(root, baseline, *anchor) for anchor in anchors):
            errors.append(f'{number}: missing or invalid baseline anchor: {line.strip()}')
    if task.get('behavior') is True:
        for title in ('结构变化', '门的盲区'):
            if not any(line.strip() and not HEADING.fullmatch(line)
                       for _, line in content.get(title, [])):
                errors.append(f'missing or empty section: {title}')
    return errors + constraint_errors(root, task, text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ticket', required=True)
    parser.add_argument('--at-dispatch', action='store_true',
                        help='also require baseline..HEAD to stay in scope (catches a stale baseline before dispatch)')
    args = parser.parse_args()
    try:
        errors = lint(ROOT, args.ticket)
        if args.at_dispatch:
            scope = subprocess.run([sys.executable, str(ROOT / 'tools/check_scope.py'), '--ticket', args.ticket,
                                    '--head', 'HEAD'], cwd=ROOT, capture_output=True, text=True)
            errors += [] if scope.returncode == 0 else [f'baseline..HEAD: {(scope.stdout + scope.stderr).strip()}']
    except (OSError, KeyError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
        errors = [str(exc)]
    if errors:
        parser.exit(1, '\n'.join(f'TICKET LINT ERROR: {error}' for error in errors) + '\n')
    print(f'PASS ticket lint {args.ticket}')


if __name__ == '__main__':
    main()

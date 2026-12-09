"""Check context limits and derive archive exemptions from current source paths."""

import argparse
import ast
from collections import defaultdict
import json
import re
import subprocess

from task_scope import ROOT, TASK_DIR


PATH_REF = re.compile(r'(?<![\w/-])(?:docs/REPORTS/[\w./-]+|ops/tasks/[\w./-]+|'
                      r'docs/TICKET_[\w.-]+|docs/(?:[\w.-]+/)*[\w.-]+\.md)', re.I)
REF_SCOPE = ('tools', 'tests', 'config', 'web', '*.ps1')


def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root, encoding='utf-8').rstrip('\n')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def static_text(node, names):
    match node:
        case ast.Constant(value=str() as value):
            return value
        case ast.Name(id=name):
            return names.get(name, '')
        case ast.BinOp(left=left, op=ast.Div(), right=right):
            return '/'.join(filter(None, (static_text(left, names), static_text(right, names))))
        case ast.BinOp(left=left, op=ast.Add(), right=right):
            first, second = static_text(left, names), static_text(right, names)
            return first + second if first and second else ''
        case ast.JoinedStr(values=parts):
            values = [static_text(part, names) for part in parts]
            return ''.join(values) if all(values) else ''
        case ast.FormattedValue(value=value):
            return static_text(value, names)
        case ast.Call(func=ast.Name(id='Path'), args=[value]):
            return static_text(value, names)
    return ''


def python_paths(path, text):
    tree = ast.parse(text, filename=path)
    names = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    names[target.id] = static_text(stmt.value, names)
    for node in ast.walk(tree):
        if isinstance(node, (ast.BinOp, ast.JoinedStr)):
            yield node.lineno, static_text(node, names)
        if isinstance(node, ast.Call) and len(node.args) > 1 and isinstance(node.args[0], ast.Name):
            if node.args[0].id != 'ROOT':
                continue
            direct = isinstance(node.func, ast.Name) and node.func.id == 'load_task'
            lint = isinstance(node.func, ast.Attribute) and node.func.attr == 'lint'
            ticket = static_text(node.args[1], names)
            if ticket and (direct or lint):
                yield node.lineno, f'{TASK_DIR}/{ticket}.json'


def references(root):
    sources = git(root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', *REF_SCOPE)
    found = defaultdict(set)
    for source in sorted(set(sources.split('\0')) - {''}):
        path = root / source
        if not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        text = path.read_text(encoding='utf-8-sig', errors='replace')
        chunks = list(enumerate(text.splitlines(), 1))
        if path.suffix == '.py':
            chunks.extend(python_paths(source, text))
        for line, chunk in chunks:
            for match in PATH_REF.finditer(re.sub(r'\\+', '/', chunk)):
                target = match[0].rstrip('./')
                found[target.casefold()].add((source, line))
    for task in (root / TASK_DIR).glob('*.json'):
        source = task.relative_to(root).as_posix()
        if source.casefold() in found:
            brief = read_json(task).get('brief')
            if brief:
                found[brief.casefold()].update(found[source.casefold()])
    return {target: sorted(sites) for target, sites in sorted(found.items())}


def closed_tickets(root):
    from state import C_SERIES_BASE, merged_tickets

    closed = merged_tickets('main') if root == ROOT and subprocess.run(
        ['git', 'cat-file', '-e', C_SERIES_BASE], cwd=root, capture_output=True).returncode == 0 else {}
    for row in git(root, 'log', '--first-parent', '--format=%P%x09%s', 'main',
                   '--grep=^Accept .* complexity$').splitlines():
        parent, subject = row.split('\t', 1)
        if parent and subject.startswith('Accept ') and subject.endswith(' complexity'):
            closed[subject[7:-11]] = parent.split()[0]
    complexity = 'ops/complexity.json'
    record = subprocess.run(['git', 'show', f'main:{complexity}'], cwd=root, capture_output=True)
    if record.returncode == 0:
        for row in json.loads(record.stdout)['history']:
            name = row['ticket']
            if name not in closed:
                evidence = git(root, 'log', '-1', '--first-parent', '--no-patch', '--format=%H',
                               '-S', f'"ticket": "{name}"', 'main', '--', complexity)
                if evidence:
                    closed[name] = evidence
    ledger = root / 'archive/ledger.jsonl'
    if ledger.is_file():
        for line in ledger.read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            closed.setdefault(row['ticket'], row['commit'])
    return closed


def constraints(root):
    rows = read_json(root / 'ops/constraints.json')['constraints']
    result = {}
    for row in rows:
        key = row['id']
        if not isinstance(key, str) or not key or key in result:
            raise ValueError('invalid or duplicate constraint id')
        if not all(isinstance(row.get(field), str) and row[field].strip()
                   for field in ('rule', 'why', 'reopen', 'anchor')):
            raise ValueError(f'{key}: missing constraint text or anchor')
        paths = row['paths']
        if not isinstance(paths, list) or not paths or not all(
                isinstance(path, str) and path.strip('/') for path in paths):
            raise ValueError(f'{key}: missing constraint paths')
        path, _, anchor = row['anchor'].partition(':')
        source = (root / path).resolve()
        if (not source.is_relative_to(root) or not source.is_file()
                or anchor and (not anchor.isdecimal() or not 1 <= int(anchor) <= len(
                    source.read_text(encoding='utf-8-sig').splitlines()))):
            raise ValueError(f'{key}: invalid constraint anchor')
        result[key] = paths
    return result


def cap_errors(root):
    constraints(root)
    refs = references(root)
    closed = closed_tickets(root)
    capped = {'AGENTS.md': 30, 'ops/CONTINUE.md': 60}
    errors = []
    for path in sorted((root / TASK_DIR).glob('*.json')):
        task = read_json(path)
        relative = path.relative_to(root).as_posix()
        if task['id'] in closed:
            if relative.casefold() not in refs:
                errors.append(f'archive closed ticket {relative}')
        else:
            for brief in (task.get('brief', ''), *task.get('allowed', [])):
                if brief.startswith('docs/TICKET_') and (root / brief).is_file():
                    capped[brief] = 85
            if task.get('brief') and task['brief'] not in capped:
                errors.append(f'missing active brief: {task["brief"]}')
    for path, limit in capped.items():
        if len((root / path).read_text(encoding='utf-8-sig').splitlines()) > limit:
            errors.append(f'{path} exceeds {limit} lines')
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--references', action='store_true')
    args = parser.parse_args()
    try:
        if args.references:
            print(json.dumps(references(ROOT), indent=2))
            return
        errors = cap_errors(ROOT)
        if errors:
            parser.exit(1, '\n'.join(errors) + '\n')
    except (OSError, KeyError, ValueError, TypeError, SyntaxError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'CONTEXT CAPS ERROR: {exc}\n')
    print('PASS context caps')


if __name__ == '__main__':
    main()

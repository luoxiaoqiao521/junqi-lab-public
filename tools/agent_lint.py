"""Check changed instructions and explicitly supplied agent artifacts."""

import argparse
import ast
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess

from task_scope import ROOT, load_task


LIMIT = 60
SOURCES = ('core', 'observe', 'belief', 'strategy', 'sim', 'web', 'tools', 'tests')
TEXT_PATHS = (*SOURCES, 'AGENTS.md', 'docs', 'ops')
# 原因 (user, 2026-12-11): every result must say why it came out that way, not only the numbers.
RECEIPT_FIELDS = ('结论', '原因', '做了什么', '门槛', '产物', '未确认', '关键数', '待决问题')
FAILED = re.compile(r'未通过|不通过|停止|停票|失败|作废|不确定')
RETRO_PARTS = ('疏漏', '不足', '改进')
ARCHIVE = re.compile(
    r"(?i)(?:data[/\\]+raw|勇芳_军棋迷)[/\\]+[^\s`'<>\"]+"
    r"|[^\s`'\"<>/\\]+\.(?:jq[mshlrg]|jgs)(?![\w.])"
)
ANCHOR = re.compile(
    r'(?<![\w/:.-])((?:[\w.-]+/)*[\w-]+\.[a-zA-Z]\w*):'
    r'(L?\d+(?:(?:-|–|—)L?\d+)?(?:,\s*L?\d+(?:(?:-|–|—)L?\d+)?)*)'
)
ISOLATED = re.compile(
    r'(?i)(?:\bpython(?:\.exe)?\b|\$python\b)[^\n|;]*?(?<![\w-])-I(?![\w-])'
    r'[^\n|;]*?\b(?:state|check_scope)\.py\b'
)
BASH_BLOCK = re.compile(r'^\s*```(?:sh|bash)\s*\n(.*?)^\s*```[ \t]*$', re.M | re.S)


def git(*args, check=True):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, check=check)


def read(path):
    if path.resolve().is_relative_to(ROOT / 'data') or ARCHIVE.search(path.as_posix()):
        raise ValueError('archive path')
    return path.read_text(encoding='utf-8-sig')


def count_lines(text):
    return len(text.strip('\n').splitlines())


def check_artifact(kind, text):
    errors = []
    if kind == 'dispatch' and count_lines(text) > 5:
        errors.append('dispatch exceeds 5 lines')
    if kind == 'receipt':
        # A failed, stopped or inconclusive receipt adds one 复盘 line (user, 2026-12-11).
        verdict = re.search(r'^\s*(?:[-*]\s+)?结论\s+(.*)$', text, re.M)
        failed = bool(verdict and FAILED.search(verdict.group(1)))
        if count_lines(text) > (17 if failed else 16):
            errors.append(f'format R exceeds {17 if failed else 16} lines')
        for field in RECEIPT_FIELDS:
            if not re.search(rf'^\s*(?:[-*]\s+)?{field}\s+\S', text, re.M):
                errors.append(f'receipt missing {field}')
        if failed:
            review = re.search(r'^\s*(?:[-*]\s+)?复盘\s+(.*)$', text, re.M)
            if not review or not all(part in review.group(1) for part in RETRO_PARTS):
                errors.append('failed receipt needs 复盘 with 疏漏：…；不足：…；改进：…')
    if kind in {'receipt', 'dispatch'} and not text.strip():
        errors.append('empty agent artifact')
    if ARCHIVE.search(text):
        errors.append('private archive reference')
    if kind == 'dispatch':
        errors.extend(check_commands(Path('dispatch.md'), text))
    return errors


def check_bash(text):
    pipefail = False
    for command in text.replace('\\\n', '').splitlines():
        # Keep quoted operators out of the pipeline check.
        lexer = shlex.shlex(command, posix=False, punctuation_chars='|&;()')
        lexer.whitespace_split = True
        try:
            tokens = list(lexer)
        except ValueError:
            continue
        if not tokens:
            continue
        if tokens[0] == 'set' and tokens[-1] == 'pipefail' and len(tokens) >= 3:
            option = tokens[-2]
            if re.fullmatch(r'[+-][a-zA-Z]*o', option):
                pipefail = option.startswith('-')
        if ('|' in tokens or '|&' in tokens) and not pipefail:
            return ['Bash pipeline requires set -o pipefail']
    return []


def check_commands(path, text):
    commands = text.replace('\\\n', ' ').replace('`\n', ' ')
    errors = ['use plain Python for state and scope commands'] if ISOLATED.search(commands) else []
    if path.suffix in {'.sh', '.bash'}:
        return errors + check_bash(text)
    if path.suffix == '.md':
        for block in BASH_BLOCK.findall(text):
            errors.extend(check_bash(block))
    return errors


def check_anchors(text, read_at_open):
    errors = []
    for name, ranges in ANCHOR.findall(text):
        if ARCHIVE.search(name) or name.startswith(('data/', 'third_party/')) or '..' in name.split('/'):
            errors.append('private ticket anchor')
            continue
        lines = read_at_open(name)
        for line_range in ranges.split(','):
            positions = [int(value) for value in re.findall(r'\d+', line_range)]
            if not 1 <= positions[0] <= positions[-1] <= lines:
                errors.append(f'ticket anchor out of range at opening: {name}:{line_range.strip()}')
    return errors


def python_spans(text):
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    return [(node.lineno, node.end_lineno) for node in ast.walk(ast.parse(text))
            if isinstance(node, functions)]


def powershell_spans(path):
    script = r'''
        $parseErrors = $null
        $tree = [System.Management.Automation.Language.Parser]::ParseFile($env:JUNQI_LINT_FILE, [ref]$null, [ref]$parseErrors)
        if ($parseErrors) { exit 1 }
        $nodes = $tree.FindAll({
            param($node)
            $node -is [System.Management.Automation.Language.FunctionDefinitionAst]
        }, $true)
        $nodes | ForEach-Object { "$($_.Extent.StartLineNumber) $($_.Extent.EndLineNumber)" }
    '''
    result = subprocess.run(['pwsh', '-NoProfile', '-NonInteractive', '-Command', script],
                            env={**os.environ, 'JUNQI_LINT_FILE': str(path)}, check=True,
                            capture_output=True, text=True)
    return [tuple(map(int, line.split())) for line in result.stdout.splitlines() if line.strip()]


def cpp_spans(path):
    installed = Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)'))
    tidy = shutil.which('clang-tidy') or (installed / 'Microsoft Visual Studio/2022/BuildTools'
                                                    / 'VC/Tools/Llvm/x64/bin/clang-tidy.exe')
    config = '{CheckOptions: {readability-function-size.LineThreshold: 0}}'
    result = subprocess.run([tidy, '--checks=-*,readability-function-size', f'--config={config}',
                             '--quiet', str(path), '--', '-x', 'c++', '-std=c++17', '-Icore'],
                            cwd=ROOT, capture_output=True, text=True, errors='replace')
    if result.returncode:
        raise ValueError('clang-tidy could not parse changed C++ source')
    notes = re.findall(r'^(.+):(\d+):\d+: note: (\d+) lines including whitespace', result.stdout, re.M)
    return [(int(start), int(start) + int(span)) for name, start, span in notes
            if Path(name.strip()).resolve() == path]


def check_functions(path, text, changed):
    if path.suffix == '.py':
        spans = python_spans(text)
    elif path.suffix == '.ps1':
        spans = powershell_spans(path)
    elif path.suffix in {'.cpp', '.h'}:
        spans = cpp_spans(path)
    else:
        return []
    return [f'function at line {start} exceeds {LIMIT} lines'
            for start, end in spans if end - start + 1 > LIMIT
            and any(start <= last and end >= first for first, last in changed)]


def paths_since(baseline):
    changed = git('diff', '--name-only', '--no-renames', '-z', baseline, '--', *TEXT_PATHS)
    new = git('ls-files', '--others', '--exclude-standard', '-z', '--', *TEXT_PATHS)
    return sorted(set((changed.stdout + new.stdout).decode('utf-8').split('\0')) - {''})


def changed_lines(baseline, name, text):
    diff = git('diff', '--no-ext-diff', '--unified=0', baseline, '--', name).stdout.decode('utf-8', 'replace')
    if not diff:
        return [(1, count_lines(text))]
    spans = re.findall(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', diff, re.M)
    return [(int(start), int(start) + max(1, int(size or '1')) - 1) for start, size in spans]


def check_rework(task, root=ROOT):
    """TASK_AMENDMENTS rework cap and heterogeneous audit: records must exist before work continues."""
    rounds = task.get('design_rounds', 0)
    if type(rounds) is not int or rounds < 0:
        return ['design_rounds must be a non-negative integer']
    def recorded(key):
        value = task.get(key)
        return isinstance(value, str) and (root / value).is_file()
    errors = []
    if rounds >= 2 and not recorded('redesign_audit'):
        errors.append('design_rounds >= 2 needs redesign_audit: path of the audited redesign record')
    if rounds >= 3 and not str(task.get('user_ruling', '')).strip():
        errors.append('design_rounds >= 3 needs user_ruling: the user decides the next step')
    if task.get('promotion_allowed') and not recorded('promotion_audit'):
        errors.append('promotion_allowed needs promotion_audit: path of the audit record')
    return errors


def check_tree(task):
    baseline = task['baseline']
    errors = [f'ops/tasks/{task["id"]}.json: {error}' for error in check_rework(task)]
    for name in paths_since(baseline):
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            continue
        if path.suffix not in {'.md', '.sh', '.bash', '.py', '.ps1', '.cpp', '.h'}:
            continue
        if path.suffix == '.md' and name.startswith('docs/REPORTS/'):
            if name == f'docs/REPORTS/{task["id"]}.md':
                errors.extend(check_artifact('receipt', read(path)))
            continue
        text = read(path)
        if name == 'docs/DISPATCH_TEMPLATE.md':
            sample = re.search(r'```text\n(.*?)\n```', text, re.S)
            errors.extend(check_artifact('dispatch', sample[1] if sample else ''))
        errors.extend(f'{name}: {error}' for error in check_commands(path, text))
        if name.split('/', 1)[0] in SOURCES:
            changed = changed_lines(baseline, name, text)
            errors.extend(f'{name}: {error}' for error in check_functions(path, text, changed))
    brief = task.get('brief')
    if brief:
        def at_open(name):
            blob = git('show', f'{baseline}:{name}', check=False)
            return len(blob.stdout.splitlines()) if blob.returncode == 0 else 0
        errors.extend(check_anchors(read(ROOT / brief), at_open))
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--ticket')
    for kind in ('receipt', 'dispatch', 'log'):
        selection.add_argument(f'--{kind}', type=Path)
    args = parser.parse_args()
    try:
        artifacts = [(kind, getattr(args, kind)) for kind in ('receipt', 'dispatch', 'log')]
        selected = next(((kind, path) for kind, path in artifacts if path is not None), None)
        if selected:
            kind, path = selected
            errors = check_artifact(kind, read(path))
        else:
            errors = check_tree(load_task(ticket=args.ticket))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f'AGENT LINT ERROR: {type(error).__name__}\n')
    if errors:
        parser.exit(1, 'AGENT LINT ERROR: ' + '\n'.join(errors) + '\n')
    print('PASS agent lint')


if __name__ == '__main__':
    main()

"""Positive controls and one failing example for each D2 lint rule."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))

from agent_lint import RECEIPT_FIELDS, check_anchors, check_commands, check_functions


def artifact(kind, text, error=None):
    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / 'artifact.txt'
        path.write_text(text, encoding='utf-8')
        run = subprocess.run([sys.executable, '-X', 'utf8', 'tools/agent_lint.py', f'--{kind}', str(path)],
                             cwd=ROOT, capture_output=True, encoding='utf-8')
    return run.returncode == (1 if error else 0) and (not error or error in run.stderr)


def function_limits():
    languages = {
        '.py': ('def subject():', '    pass', ''),
        '.ps1': ('function subject {', '    $null = 0', '}'),
        '.cpp': ('void subject() {', '    (void)0;', '}'),
    }
    results = {}
    with tempfile.TemporaryDirectory() as temporary:
        for suffix, (start, body, end) in languages.items():
            path = Path(temporary) / f'fixture{suffix}'
            edges = {}
            for length in (60, 61):
                text = '\n'.join([start, *([body] * (length - 1 - bool(end))), *([end] if end else [])])
                path.write_text(text, encoding='utf-8')
                edges[length] = check_functions(path, text, [(1, length)])
            results[f'function{suffix}'] = edges[60] == [] and edges[61] == [
                'function at line 1 exceeds 60 lines']
            results[f'grandfather{suffix}'] = not check_functions(path, text, [(62, 63)])
    return results


def main():
    receipt = '\n'.join(f'{field} 示例' for field in RECEIPT_FIELDS)
    omitted = '\n'.join(receipt.splitlines()[1:])
    bash = Path('fixture.sh')
    def at_open(name):
        return {'tools/check.ps1': 160}.get(name, 0)
    gates = {
        'receipt': artifact('receipt', receipt) and artifact('receipt', omitted, 'receipt missing 结论'),
        'format_r': artifact('receipt', receipt + '\n' * 9 + 'end', 'format R exceeds 15 lines'),
        'dispatch': artifact('dispatch', 'a\nb\nc\nd\ne') and
                    artifact('dispatch', 'a\nb\nc\nd\ne\nf', 'dispatch exceeds 5 lines'),
        'pipefail': not check_commands(bash, 'set -euo pipefail\nprintf x | cat') and
                    all(check_commands(bash, body) for body in ('printf x | cat', 'set pipefail\nprintf x | cat')),
        'isolated_python': not check_commands(bash, 'python -B tools/state.py') and
                           all(check_commands(bash, f'python -I tools/{tool}.py')
                               for tool in ('state', 'check_scope')),
        'privacy': artifact('log', 'synthetic event 1') and all(
            artifact(kind, text, 'private archive reference') for kind, text in (
                ('receipt', receipt + '\ndata/raw/example'), ('log', 'sample.jqh'),
                ('dispatch', r'open data\raw\example'))),
        'anchors': not check_anchors('tools/check.ps1:1–160', at_open) and all(
            check_anchors(anchor, at_open) for anchor in (
                'tools/check.ps1:161', 'tools/check.ps1:1–4,161', 'tools/missing.py:1')),
        **function_limits(),
    }
    print(json.dumps({'gates': gates}))
    return 0 if all(gates.values()) else 1


if __name__ == '__main__':
    sys.exit(main())

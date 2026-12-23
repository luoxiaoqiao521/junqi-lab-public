"""Finish tests of the 2026-12-22 overhaul (approved row OVERHAUL-fast-half-props).

usage: python tools/codebase.py half         code lines tracked by git, against half of the count before the overhaul
       python tools/codebase.py properties   every fixed bug has a property test that passes now and fails on the old behaviour
       python tools/codebase.py speed        the module benchmark reaches its registered ratios with identical output
Exit 0 = the goal holds. The code before the overhaul is at git ref refs/backup/pre-overhaul.
"""
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = 169_620  # working tree on 2026-12-22, 1,258 files, counted the same way
CODE = {'.py', '.cpp', '.h', '.hpp', '.js', '.css', '.html', '.ps1', '.cmd', '.sh', '.ts'}


def half():
    names = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, capture_output=True, check=True).stdout.decode('utf-8').split('\0')
    lines = Counter()
    for f in map(Path, filter(None, names)):
        if f.suffix in CODE and (ROOT / f).is_file():
            with open(ROOT / f, 'rb') as code:
                lines[f.parts[0] if len(f.parts) > 1 else '(root)'] += sum(1 for _ in code)
    total = sum(lines.values())
    print(f'{total:,} code lines = {total / BASELINE:.1%} of {BASELINE:,};', ', '.join(f'{k} {n:,}' for k, n in lines.most_common()))
    return total <= BASELINE / 2


def run(script, *modes):
    if not (ROOT / script).is_file():
        print(f'{script} does not exist yet')
        return False
    return all(subprocess.run([sys.executable, script, *mode], cwd=ROOT).returncode == 0 for mode in modes)


GOALS = {'half': half, 'properties': lambda: run('tests/properties/run.py', [], ['--prove']),
         'speed': lambda: run('tools/bench.py', ['--check'])}
if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in GOALS:
        raise SystemExit(__doc__)
    sys.exit(0 if GOALS[sys.argv[1]]() else 1)

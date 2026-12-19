"""Run one N5 arena command under tools/cpu_lock.py with a hidden console (JB removed from the environment).

usage: python tests/n5/launch.py <exe> <out.jsonl> <arena args...>
Run from the worktree root (data junction). stdout -> out, stderr -> out with .err.
"""
import os, subprocess, sys
from pathlib import Path

exe, out, args = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
env = {k: v for k, v in os.environ.items() if k != 'JB'}
env['PYTHONIOENCODING'] = 'utf-8'
cmd = [sys.executable, 'D:/junqi-lab/tools/cpu_lock.py', '--', exe, *args]
with out.open('wb') as so, out.with_suffix('.err').open('wb') as se:
    code = subprocess.run(cmd, stdout=so, stderr=se, env=env,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode
print(f'exit {code} out {out}')
sys.exit(code)

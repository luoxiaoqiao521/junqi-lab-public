"""Run one C1w arena command under tools/cpu_lock.py with a hidden console; wait and report the exit code.

usage: python tests/c1w/launch.py <jb 0|1> <out.jsonl> <arena args...>
Run from the worktree root (data junction). stdout -> out, stderr -> out with .err.
"""
import os, subprocess, sys
from pathlib import Path

jb, out, args = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
exe = os.environ.get('C1W_EXE', 'D:/junqi-lab/build/c1w/c1w1.exe')
env = dict(os.environ, JB=jb, PYTHONIOENCODING='utf-8')
cmd = [sys.executable, 'D:/junqi-lab/tools/cpu_lock.py', '--', exe, *args]
with out.open('wb') as so, out.with_suffix('.err').open('wb') as se:
    code = subprocess.run(cmd, stdout=so, stderr=se, env=env,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode
print(f'exit {code} out {out}')
sys.exit(code)

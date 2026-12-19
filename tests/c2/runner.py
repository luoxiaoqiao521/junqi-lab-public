"""Run a list of commands (JSON) sequentially inside one CPU-lock hold.
Each step: {"cmd": [...], "out": path, "env": {...}}; cwd is the C2 worktree.
Usage (always via tools/cpu_lock.py): python tests/c2/runner.py <steps.json>
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def main(plan):
    steps = json.loads(Path(plan).read_text(encoding='utf-8'))
    log = Path(plan).with_suffix('.log')
    for step in steps:
        out = Path(step['out'])
        assert not out.exists(), out
        env = dict(os.environ, **step.get('env', {}))
        start = time.time()
        with out.open('xb') as f, (out.with_suffix(out.suffix + '.err')).open('wb') as err:
            rc = subprocess.run(step['cmd'], cwd=REPO, env=env, stdout=f, stderr=err,
                                stdin=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode
        with log.open('a', encoding='utf-8') as f:
            f.write(json.dumps(dict(cmd=[str(c) for c in step['cmd']], out=str(out), rc=rc,
                                    seconds=time.time() - start)) + '\n')
        if rc:
            sys.exit(rc)


if __name__ == '__main__':
    main(sys.argv[1])

"""One process tree, one lock accounting window, no detached grandchildren."""
from pathlib import Path
from datetime import datetime, timezone
import json
import os
import subprocess
import sys
import time

def main():
    conf=json.loads(Path(sys.argv[1]).read_bytes())
    if 'held_reason' in conf:
        raise SystemExit('HELD: '+conf['held_reason'])
    owner=Path('D:/junqi-lab/.git/cpu.lock/owner.json')
    assert json.loads(owner.read_bytes())['pid']>0
    # cpu_lock writes this file immediately after acquisition. Reserve 100 ms.
    start=owner.stat().st_mtime-.1
    end=min(start+60*conf['minutes'],datetime.fromisoformat(conf['stop']).timestamp())
    if time.time()>=end:
        raise SystemExit('BLOCK_EXPIRED')
    env=dict(os.environ,B7_LOCK_START=str(start))
    proc=subprocess.Popen([conf['python'],'-B',conf['script'],sys.argv[1]],env=env,
                          stdin=subprocess.DEVNULL,stdout=sys.stdout,stderr=sys.stderr,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        return proc.wait(timeout=max(.01,end-time.time()))
    except subprocess.TimeoutExpired:
        subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],
                       creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdout=sys.stderr)
        proc.wait()
        print('BLOCK_EXPIRED',datetime.now(timezone.utc).isoformat(),file=sys.stderr)
        return 124

if __name__=='__main__':
    sys.exit(main())

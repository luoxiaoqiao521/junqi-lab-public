"""N7 screen driver (tests/n7/prereg.json): waves of 150 pairs per arm vs HV11, stop an arm on CROSSED / FUTILE /
NOT_CROSSED. Each wave is one arena call under tools/cpu_lock.py (EV row N7B). Run from the worktree root.
usage: python tests/n7/screen.py <exe tag> [arm ...]        (default both arms)
       python tests/n7/screen.py <exe tag> confirm <arm>     (split 2 12250, 450 pairs)
Outputs D:/junqi-lab/build/n7/runs/<arm>_w<k>.jsonl (+ .err, .run.json); stdout = cumulative screen.py stats."""
from hashlib import sha256
import json
import os
import subprocess
import sys
import time
from pathlib import Path

WORK = Path('D:/junqi-lab/build/n7')
RUNS = WORK / 'runs'
B3 = 'data/derived/hv3/b3-1.bin'
NET = 'D:/junqi-lab/build/b7/runs/mixadj/net.bin'
CHOSEN = Path('D:/junqi-lab/build/b5/chosen.txt')
PINS = {Path(B3): '584ea1cecbc42664d2b7f8b62391bf62aaed998a9c5d6e14002c72d8730771d9',
        Path(NET): 'f2724a527b986365e3e5c403f1b37d78e06b41bba549ab98ceceb0e42af3048e',
        CHOSEN: '6afcd285dd4a96e3dcc2b7f1802967b6efa9baa3b686bc8aebd8b3775bee433a'}
WAVES = {'N7a': [40000, 40150, 40300], 'N7b': [40450, 40600, 40750]}


def digest(p):
    return sha256(Path(p).read_bytes()).hexdigest()


def run(tag, name, arm, split, start, pairs):
    exe = WORK / f'{tag}.exe'
    pins = dict(PINS)
    pins[exe] = json.loads((WORK / f'{tag}.build.json').read_text())['exe']
    bad = {str(p): digest(p) for p, h in pins.items() if digest(p) != h}
    assert not bad, bad
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f'{name}.jsonl'
    assert not out.exists(), 'new name per run'
    cmd = [sys.executable, 'D:/junqi-lab/tools/cpu_lock.py', '--', str(exe), 'match', B3, NET, 'tests/n7/config.json',
           str(CHOSEN), arm, str(split), str(start), str(pairs)]
    env = dict(os.environ, JUNQI_EV_ROW='N7B')
    t0 = time.time()
    with out.open('xb') as so, (RUNS / f'{name}.err').open('wb') as se:
        rc = subprocess.run(cmd, stdout=so, stderr=se, stdin=subprocess.DEVNULL, env=env,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode
    meta = dict(name=name, cmd=cmd[3:], rc=rc, seconds=round(time.time() - t0, 1),
                pins={str(p): h for p, h in pins.items()}, config=digest('tests/n7/config.json'))
    (RUNS / f'{name}.run.json').write_text(json.dumps(meta, indent=1) + '\n')
    assert rc == 0, (name, rc)
    return out


def stats(files):
    out = subprocess.run([sys.executable, 'tests/c1/screen.py', *map(str, files)], capture_output=True, text=True,
                         check=True)
    return json.loads(out.stdout)


def main(tag, arms):
    if arms[:1] == ['confirm']:
        arm = arms[1]
        f = run(tag, f'{arm}_confirm', arm, 2, 12250, 450)
        print(json.dumps(dict(arm=arm, confirm=True, **stats([f]))), flush=True)
        return
    live = {arm: [] for arm in (arms or WAVES)}
    for wave in range(3):
        for arm in list(live):
            if live[arm] is None:
                continue
            live[arm].append(run(tag, f'{arm}_w{wave + 1}', arm, 1, WAVES[arm][wave], 150))
            st = stats(live[arm])
            print(json.dumps(dict(arm=arm, wave=wave + 1, **st)), flush=True)
            if st.get('verdict') in ('CROSSED', 'FUTILE', 'NOT_CROSSED'):
                live[arm] = None


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:])

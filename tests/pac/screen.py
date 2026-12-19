"""PAC screen driver (tests/pac/prereg.json): waves of 150 pairs per arm, stop an arm on CROSSED or FUTILE.
usage: JUNQI_EV_ROW=PAC python tests/pac/screen.py <exe tag>"""
import json
import subprocess
import sys
from pathlib import Path

RUNS = Path('D:/junqi-lab/build/fw1/runs')
ARMS = {1: ('M', [22450, 22600, 22750]), 5: ('MP', [22900, 23050, 23200])}


def stats(files):
    out = subprocess.run([sys.executable, 'tests/c1/screen.py', *map(str, files)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def main(tag):
    live = {arm: [] for arm in ARMS}
    for wave in range(3):
        for arm, (name, starts) in ARMS.items():
            if live[arm] is None:
                continue
            run = f'pac_{name}_w{wave + 1}'
            subprocess.run([sys.executable, 'tests/fw1/run.py', tag, run, 'pac', str(arm), '1', str(starts[wave]), '150'], check=True)
            live[arm].append(RUNS / f'{run}.jsonl')
            st = stats(live[arm])
            print(json.dumps(dict(arm=f'PAC-{name}', wave=wave + 1, **st)), flush=True)
            if st.get('verdict') in ('CROSSED', 'FUTILE', 'NOT_CROSSED'):
                live[arm] = None


if __name__ == '__main__':
    main(sys.argv[1])

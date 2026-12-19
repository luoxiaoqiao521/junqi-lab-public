"""Read aggregate progress only. Never use any incomplete result to select a run."""
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
import json
import struct

root = Path('build/c6h')
now = datetime.now(timezone.utc)
parts = [0,0]
states = {}
for p in sorted(root.rglob('*.run.json')):
    m = json.loads(p.read_text())
    states.setdefault(m['queue'],Counter())[m['status']]+=1
    if m['id'].startswith('part'):
        start, end = map(int,m['cmd'][3:5])
        parts[1] += end-start
        if m['status']=='done':
            parts[0] += end-start
        elif Path(m['cmd'][-1]).exists():
            with Path(m['cmd'][-1]).open('rb') as f:
                size = 3121*4
                rows = f.seek(0,2)//size
                if rows:
                    f.seek((rows-1)*size)
                    parts[0] += int(struct.unpack('<f',f.read(4))[0])-start+1
        continue
    if m['status']!='running':
        continue
    elapsed = (now-datetime.fromisoformat(m['start'])).total_seconds()/60
    name = m['id']
    if name in ('g1','g3','h5'):
        lo,hi = int(m['cmd'][3]),int(m['cmd'][4])
        cols = (129*24+17+8)*4
        with Path(m['cmd'][-1]).open('rb') as f:
            rows = f.seek(0,2)//cols
            if not rows:
                continue
            f.seek((rows-1)*cols)
            i = int(struct.unpack('<f',f.read(4))[0])
        assert lo<=i<hi
        n,total = i-lo+1,hi-lo
    else:
        with Path(str(p)[:-9]).open('rb') as f:
            n,total = sum(line.endswith(b'\n') for line in f),m['expected']
    print(f'{name}: {n}/{total} written, {elapsed:.1f} min elapsed, progress only')
if parts[1]:
    print(f'shards: {parts[0]}/{parts[1]}, progress only')
for name,counts in sorted(states.items()):
    print(name,dict(counts))

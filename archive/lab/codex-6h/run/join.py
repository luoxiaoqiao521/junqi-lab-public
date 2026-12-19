"""Only concatenate complete, ordered shards. Compare both interrupted prefixes independently."""
from pathlib import Path
import hashlib
import json
import shutil
import sys

d=Path('build/c6h')
target=d/'g3-complete.pos'
assert not target.exists()
n,total=0,0
with target.open('xb') as out:
    for k in range(32):
        f=d/f'part{k:02}'
        m=json.loads(f.with_suffix('.json').read_bytes())
        assert f.with_suffix('.pos').stat().st_size==m['rows']*(8+3113)*4
        n+=m['games']
        total+=m['rows']
        with f.with_suffix('.pos').open('rb') as inp:
            shutil.copyfileobj(inp,out,1<<20)
assert n==5894 and target.stat().st_size==total*3121*4
proofs=[]
for f in ['leaf-g3.pos','leaf-g3-pool.pos']:
    old=d/f
    assert 0<old.stat().st_size<target.stat().st_size
    h=hashlib.sha256()
    with old.open('rb') as a, target.open('rb') as b:
        while x:=a.read(1<<20):
            assert x==b.read(len(x)), 'partial prefix disagrees'
            h.update(x)
    proofs.append(dict(bytes=old.stat().st_size, sha256=h.hexdigest()))
print(json.dumps(dict(games=n,rows=total,matched=proofs)))

"""Assert the same deterministic rows. The short artifact is comparison-only."""
from hashlib import sha256
from pathlib import Path
import json
import sys

short, full = map(Path,sys.argv[1:])
n = short.stat().st_size
assert n>0 and full.stat().st_size>=n
h = sha256()
with short.open('rb') as a, full.open('rb') as b:
    while x:=a.read(1<<20):
        assert x==b.read(len(x)), 'parallel dump changed the byte stream'
        h.update(x)
print(json.dumps(dict(bytes=n,sha256=h.hexdigest(),match=True)))

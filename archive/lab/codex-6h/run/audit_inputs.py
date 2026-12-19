"""Check local training record headers, lengths and hashes, without reading moves into logs."""
from collections import Counter
from hashlib import file_digest
from pathlib import Path
import json
import struct

manifest = json.loads(Path('build/c6h/train-inputs.json').read_bytes())['sha256']
expected = {'g1':(2000,2500),'g3':(3500,9400)}
assert len(manifest)==6400
for group, (start, end) in expected.items():
    counts = Counter()
    for i in range(start,end):
        p = Path(f'data/derived/hv2/{group}/g-1-{i}.bin')
        with p.open('rb') as f:
            header = struct.unpack('<5i', f.read(20))
            assert header[:4] == (1,1,0,i) and header[4] in (1,2,3,4)
            f.seek(0)
            assert file_digest(f,'sha256').hexdigest()==manifest[p.as_posix()]
        n = p.stat().st_size - 20
        assert n>0 and n%2==0
        counts['games']+=1
        counts['truncated']+=int(header[4]==4)
        counts['drawn']+=int(header[4]==3)
        counts['roots']+=((n//2+8)//9) if header[4]!=4 else 0
    print(json.dumps(dict(group=group,**counts)))

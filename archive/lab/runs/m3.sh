#!/bin/bash
cd /d/junqi-lab
for d in 0 1; do
  NO_REFINE=1 python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/hv3n.exe play 1 $d v1-$d-gbdt 0 100 64 10 > data/derived/hv2/norefine-$d.jsonl 2> data/derived/hv2/norefine-$d.err
  python - data/derived/hv2/norefine-$d.jsonl <<'PY'
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
s=sum(r['units'] for r in rows)/(2*len(rows)) if rows else -1
print(sys.argv[1],'games',len(rows),'score',round(s,4),flush=True)
PY
done

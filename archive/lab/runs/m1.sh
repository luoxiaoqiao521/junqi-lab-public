#!/bin/bash
cd /d/junqi-lab
E=D:/junqi-lab/data/derived/hv2/hv3a.exe
for d in 1 0; do
  HV3_MODEL=D:/junqi-lab/data/derived/hv2/b3-$d.bin HV3_KEEP=0 python tools/cpu_lock.py -- "$E" play 1 $d v1-$d-gbdt 0 100 32 10 > data/derived/hv2/hv3a-$d.jsonl 2> data/derived/hv2/hv3a-$d.err
  python - data/derived/hv2/hv3a-$d.jsonl <<'PY'
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
s=sum(r['units'] for r in rows)/(2*len(rows)) if rows else -1
t=[sum(r[k][1] for r in rows)/max(1,sum(r[k][0] for r in rows)) for k in ('hv2','hv1')]
print(sys.argv[1],'games',len(rows),'score',round(s,4),'ms/move',[round(x) for x in t],flush=True)
PY
done

#!/bin/bash
# Focus term screens, 400 games each (dev deals 132-331), 16 workers.
cd /d/junqi-lab
for cfg in "0 0.5" "0 1.5" "1 0.5" "1 1.5"; do
  set -- $cfg
  FOCUS_K=$2 python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/hv3f.exe play 1 $1 v1-$1-gbdt 0 132 200 16 > data/derived/hv2/focus-$1-$2.jsonl 2> data/derived/hv2/focus-$1-$2.err
  python - data/derived/hv2/focus-$1-$2.jsonl <<'PY'
import json,sys,math
r=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
if not r: print(sys.argv[1],'NO ROWS'); raise SystemExit
u=[x['units']/2 for x in r]; s=sum(u)/len(u); se=(sum((v-s)**2 for v in u)/(len(u)-1))**.5/math.sqrt(len(u))
t=[sum(x[k][1] for x in r)/sum(x[k][0] for x in r) for k in ('hv2','hv1')]
print(sys.argv[1],'games',len(r),'score',round(s,4),'se',round(se,4),'ms',[round(x) for x in t],flush=True)
PY
done
echo QDONE

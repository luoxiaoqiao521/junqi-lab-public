#!/bin/bash
cd /d/junqi-lab
run() { local tag=$1 dark=$2; shift 2
  env "$@" python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/hv3s.exe play 1 $dark v1-$dark-gbdt 0 132 50 10 > data/derived/hv2/q9-$tag.jsonl 2> data/derived/hv2/q9-$tag.err
  python - data/derived/hv2/q9-$tag.jsonl <<'PY'
import json,sys,math
r=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
if not r: print(sys.argv[1],'NO ROWS'); raise SystemExit
u=[x['units']/2 for x in r]; s=sum(u)/len(u); se=(sum((v-s)**2 for v in u)/(len(u)-1))**.5/math.sqrt(len(u))
t=[sum(x[k][1] for x in r)/sum(x[k][0] for x in r) for k in ('hv2','hv1')]
print(sys.argv[1],'games',len(r),'score',round(s,4),'se',round(se,4),'ms',[round(x) for x in t],flush=True)
PY
}
run d-cap4k 0 OPT_CAP=4000
run d-cap4k-d10 0 OPT_CAP=4000 OPT_DEPTH=10
run f-cap4k 1 OPT_CAP=4000
run f-cap4k-d10 1 OPT_CAP=4000 OPT_DEPTH=10
echo QDONE

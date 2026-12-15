#!/bin/bash
# Concealment-only screens and info v2 confirmation, four-dark, dev deals 132-181 (100 games each).
cd /d/junqi-lab
E=D:/junqi-lab/data/derived/hv2/hv3c.exe
score() { python - "$1" <<'PY'
import json,sys,math
rows=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
if not rows: print(sys.argv[1],'NO ROWS'); raise SystemExit
u=[r['units']/2 for r in rows]; s=sum(u)/len(u); se=(sum((x-s)**2 for x in u)/(len(u)-1))**.5/math.sqrt(len(u))
t=[sum(r[k][1] for r in rows)/sum(r[k][0] for r in rows) for k in ('hv2','hv1')]
print(sys.argv[1],'games',len(rows),'score',round(s,4),'se',round(se,4),'ms',[round(x) for x in t],flush=True)
PY
}
run() { local tag=$1; shift
  env "$@" python tools/cpu_lock.py -- $E play 1 1 v1-1-gbdt 0 132 50 10 > data/derived/hv2/q5-$tag.jsonl 2> data/derived/hv2/q5-$tag.err
  score data/derived/hv2/q5-$tag.jsonl
}
run info2-025 INFO2_K=0.25
run conceal-05 CONCEAL_K=0.5
run conceal-15 CONCEAL_K=1.5
echo QDONE

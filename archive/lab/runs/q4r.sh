#!/bin/bash
# Targeted checks, 50 fresh dev deals (132-181) = 100 games each.
cd /d/junqi-lab
E=D:/junqi-lab/data/derived/hv2/hv3y.exe
M=D:/junqi-lab/data/derived/hv2/b3-1.bin
score() { python - "$1" <<'PY'
import json,sys,math
rows=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
if not rows: print(sys.argv[1],'NO ROWS'); raise SystemExit
u=[r['units']/2 for r in rows]; s=sum(u)/len(u); se=(sum((x-s)**2 for x in u)/(len(u)-1))**.5/math.sqrt(len(u))
t=[sum(r[k][1] for r in rows)/sum(r[k][0] for r in rows) for k in ('hv2','hv1')]
print(sys.argv[1],'games',len(rows),'score',round(s,4),'se',round(se,4),'ms',[round(x) for x in t],flush=True)
PY
}
run() { local tag=$1 dark=$2; shift 2
  env "$@" python tools/cpu_lock.py -- $E play 1 $dark v1-$dark-gbdt 0 132 50 10 > data/derived/hv2/q4-$tag.jsonl 2> data/derived/hv2/q4-$tag.err
  score data/derived/hv2/q4-$tag.jsonl
}
run tie10 1 TIE_EPS=1.0
run tie10rand 1 TIE_EPS=1.0 TIE_RANDOM=1
run enemyonly 1 HV3_MODEL=$M HV3_SEATS=enemy
run partneronly 1 HV3_MODEL=$M HV3_SEATS=partner
run nodes2x 0 NODE_SCALE=2
echo QDONE

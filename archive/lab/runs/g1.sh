#!/bin/bash
# Gate 1: prophet-knowledge and confident-wrong controls. 32 dev deals (100-131), both seatings.
cd /d/junqi-lab
E=D:/junqi-lab/data/derived/hv2/voi10.exe
run() { # tag dark mask wrong alpha
  VOI_MASK=$3 VOI_WRONG=$4 VOI_ALPHA=$5 python tools/cpu_lock.py -- "$E" oracle 1 $2 v1-$2-gbdt 0 100 32 10 > data/derived/hv2/g1x-$1.jsonl 2> data/derived/hv2/g1x-$1.err
  python - data/derived/hv2/g1x-$1.jsonl $1 <<'PY'
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
if not rows: print(sys.argv[2],'NO ROWS'); raise SystemExit
s=sum(r['units'] for r in rows)/(2*len(rows))
n=sum(r['hv2'][2] for r in rows)/sum(r['hv2'][0] for r in rows); m=sum(r['hv1'][2] for r in rows)/sum(r['hv1'][0] for r in rows)
print(sys.argv[2],'games',len(rows),'score',round(s,4),'nodes/move',round(n),round(m),flush=True)
PY
}
run d-moved 0 6 0 1
run d-movedtop 0 7 0 1
run d-wrong20 0 8 0.2 1
run f-moved 1 6 0 1
run f-movedtop 1 7 0 1
run f-wrong20 1 8 0.2 1
run d-wrong40 0 8 0.4 1
run f-moved50 1 6 0 0.5
run d-moved50 0 6 0 0.5
run f-wrong40 1 8 0.4 1
echo DONE

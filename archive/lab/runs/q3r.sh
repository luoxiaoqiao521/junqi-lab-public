#!/bin/bash
# After the held-out test: info-rate oracle, concealment ceiling, info term v2.
cd /d/junqi-lab
score() { python - "$1" <<'PY'
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.startswith('{')]
s=sum(r['units'] for r in rows)/(2*len(rows)) if rows else -1
print(sys.argv[1],'games',len(rows),'score',round(s,4),flush=True)
PY
}
for cfg in "1 16" "1 48" "0 16" "0 48"; do
  set -- $cfg
  VOI_MASK=11 VOI_RATE=$2 python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/hv3k.exe oracle 1 $1 v1-$1-gbdt 0 100 32 10 > data/derived/hv2/free-$1-$2.jsonl 2> data/derived/hv2/free-$1-$2.err
  score data/derived/hv2/free-$1-$2.jsonl
done
for d in 1 0; do
  NO_REFINE=1 python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/hv3n.exe play 1 $d v1-$d-gbdt 0 100 64 10 > data/derived/hv2/norefine-$d.jsonl 2> data/derived/hv2/norefine-$d.err
  score data/derived/hv2/norefine-$d.jsonl
done
for k in 0.25 0.5; do
  INFO2_K=$k python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/hv3j.exe play 1 1 v1-1-gbdt 0 100 32 10 > data/derived/hv2/info2-1-$k.jsonl 2> data/derived/hv2/info2-1-$k.err
  score data/derived/hv2/info2-1-$k.jsonl
done
echo QDONE

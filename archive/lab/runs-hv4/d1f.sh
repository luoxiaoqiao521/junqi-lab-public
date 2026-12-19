#!/bin/bash
# D1 follow-up arms on the high-loss bins: substitute+judge4 vs recorded+judge4 (and the plain D1 run gives substitute+HV1).
cd /d/junqi-lab
for d in 0 1; do
  if [ $d = 1 ]; then export HV3_MODEL=D:/junqi-lab/data/derived/hv3/b3-1.bin; fi
  FOLLOW=4 python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/ct3.exe $d build/consult/hv3/d1f-cases-$d.txt 16 > build/consult/hv3/d1f-sub-$d.jsonl 2>/dev/null
  NOSUB=1 FOLLOW=4 python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/ct3.exe $d build/consult/hv3/d1f-cases-$d.txt 16 > build/consult/hv3/d1f-keep-$d.jsonl 2>/dev/null
done
echo DONE

#!/bin/bash
# D3 queue (diagnosis only; truth never reaches a player outside these runs):
#  1. base: HV1 move with one truth class injected (mask 1 enemy all, 6 enemy moved exact, 5 enemy division+), HV1 finishes
#  2. runner-up chaos baseline: HV1's best other move at the same decisions, HV1 finishes
#  3. oracle follow-up: on mask-1 decisions where truth changed the move, oracle keeps the seat 4 more moves
cd /d/junqi-lab
O=build/consult/hv3
X=D:/junqi-lab/data/derived/hv2/ct5.exe
for d in 0 1; do
  if [ $d = 1 ]; then export HV3_MODEL=D:/junqi-lab/data/derived/hv3/b3-1.bin; else unset HV3_MODEL; fi
  for mask in 1 6 5; do
    TRUTH_SUB=1 VOI_MASK=$mask python tools/cpu_lock.py -- $X $d $O/d3-cases-$d.txt 16 > $O/d3b-$d-$mask.jsonl 2> $O/d3b-$d-$mask.err
    echo "base $d $mask $(wc -l < $O/d3b-$d-$mask.jsonl) $(date +%H:%M)"
  done
done
for d in 0 1; do
  if [ $d = 1 ]; then export HV3_MODEL=D:/junqi-lab/data/derived/hv3/b3-1.bin; else unset HV3_MODEL; fi
  RUNNERUP=1 python tools/cpu_lock.py -- $X $d $O/d3-cases-$d.txt 16 > $O/d3r-$d.jsonl 2> $O/d3r-$d.err
  echo "runnerup $d $(wc -l < $O/d3r-$d.jsonl) $(date +%H:%M)"
done
for d in 0 1; do
  if [ $d = 1 ]; then export HV3_MODEL=D:/junqi-lab/data/derived/hv3/b3-1.bin; else unset HV3_MODEL; fi
  python -c "import json,sys;[print(r['dir'],r['index'],r['ply']) for r in map(json.loads,open(sys.argv[1])) if r['changed']]" $O/d3b-$d-1.jsonl > $O/d3f-cases-$d.txt
  TRUTH_SUB=1 VOI_MASK=1 FOLLOW=4 FOLLOW_TRUTH=1 python tools/cpu_lock.py -- $X $d $O/d3f-cases-$d.txt 16 > $O/d3f-$d.jsonl 2> $O/d3f-$d.err
  echo "follow $d $(wc -l < $O/d3f-cases-$d.txt) $(wc -l < $O/d3f-$d.jsonl) $(date +%H:%M)"
done
echo DONE

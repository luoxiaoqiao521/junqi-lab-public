#!/bin/bash
cd /d/junqi-lab
for d in 0 1; do
  if [ $d = 1 ]; then export HV3_MODEL=D:/junqi-lab/data/derived/hv3/b3-1.bin; fi
  for mask in 1 6 5; do
    TRUTH_SUB=1 VOI_MASK=$mask python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/ct4.exe $d build/consult/hv3/d3-cases-$d.txt 16 > build/consult/hv3/d3-$d-$mask.jsonl 2> build/consult/hv3/d3-$d-$mask.err
  done
done
echo DONE

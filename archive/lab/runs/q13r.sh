#!/bin/bash
# Mechanism probes (double-open): on judge-mined positions, how often does each candidate pick the judge's move?
cd /d/junqi-lab
run() { local tag=$1; shift
  env "$@" python tools/cpu_lock.py -- D:/junqi-lab/data/derived/hv2/bm5.exe h1 0 200 300 2 30 > build/consult/hv3/mech-$tag.txt 2> build/consult/hv3/mech-$tag.err
  echo "$tag done"
}
run control
run ext2 CAND_EXT=2
run width3 CAND_WIDTH=3
run cap4k_d10 CAND_CAP=4000 CAND_DEPTH=10
run cap4k_w3 CAND_CAP=4000 CAND_WIDTH=3
echo QDONE

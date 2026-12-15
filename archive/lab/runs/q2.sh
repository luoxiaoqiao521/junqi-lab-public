#!/bin/bash
# Relaunch after the 15:17 kill: held-out test first, then controls.
cd /d/junqi-lab
HV3_MODEL=D:/junqi-lab/data/derived/hv2/b3-1.bin HV3_KEEP=0 python tests/hv2/match.py test hv3a-test-1 hv3a 1 v1-1-gbdt 0 3000 200 > build/consult/hv3/test-hv3a-1.out 2>&1
bash build/consult/hv3/m3r.sh > build/consult/hv3/m3.out 2>&1
sed -i 's/for cfg in "1 0.5" "1 1.0" "0 0.5" "0 1.0"; do/for cfg in "1 0.5" "1 1.0"; do/' build/consult/hv3/m4r.sh
bash build/consult/hv3/m4r.sh > build/consult/hv3/m4.out 2>&1
echo QDONE >> build/consult/hv3/m4.out

# B9 state (GPU line, session junqi-lab-b9 [05279a]; trunk junqi-lab-40)

Resume here. Long runs launch via build/panel/launch_wmi.ps1 (GPU) or `python tools/runq.py run --detach` (CPU), not Popen.

## Step 0 results on B7 data (h6, per piece, gain over HV3 1.6204; B7 a01vote +0.0598, B7 single A01 ~+0.044)
| arm | inputs | h6 gain | note |
|---|---|---|---|
| s0-mlp | raw 320 | +0.0241 | |
| s0-enc (4x256, 3.3M) | raw 320 | +0.0291 | overfits after epoch 2 |
| s1-encproj | raw 320 + Sinkhorn projection | +0.0172 | projection hurts attention |
| s1-mlpproj | raw 320 + projection | +0.0293 | projection helps MLP |
| s1-encprojreg | dropout .3 wd .05 | +0.0176 | regularisation does not help |
| s2-b7in-proj (lr 3e-4) | B7 cache 566 + edge bias + projection | +0.0251 (cal +0.037, still rising) | inputs are not the gap |
| s2-b7in-noproj | same, no projection | -0.0206 (cal +0.082!) | layout memorisation: cal shares split-0 layout families, h5/h6 do not (tests/hv1/panel.h) |
| s3-* | (selection bug: kept epoch 1) | void | fixed in train1 (best=(v,...)) |
| s3-lr1e3 log | 4x256 lr 1e-3 | h5 peaks epoch 1 +0.0215, then falls to -0.019 while cal rises to +0.064 | big model memorises |
| s5-small | 3x128 (0.68M) lr 2.5e-3, h5-selected | h6 +0.0197 (h5 +0.0233) | no memorisation (cal ~ h5) |
| s5-small-lc1a | same + lc1-a (1,269 HV11 league games) | h6 +0.0413 (h5 +0.0423) | single seed; see replicate table |

## Data curve with replicates (small 3x128, 6 epochs, h5-selected, h6 once; seeds 20261219 / 2)
| train set | roots | h6 gain per seed | mean |
|---|---|---|---|
| B7 tr* only | 84,900 | +0.0197, +0.0324 | +0.026 |
| + lc1-a (all games) | 114,000 | +0.0413, +0.0400 (10-epoch schedule: +0.0294) | +0.041 (6-epoch) |
| + lc1-a + lc1-b (all games) | 191,812 | +0.0313 (best epoch 1, then memorises) | — |
| + lc1-a + lc1-b, library-only (drop chooser/E5-fixed games) | 125,087 | +0.0408, +0.0232 | +0.032 |

Reading (corrected): seed spread is about +-0.01 nat, as large as the effects. lc1-a gives about +0.014 over base (2 seeds each, ~1.6 SE); adding lc1-b gives nothing more, filtered or not. In every arm cal keeps rising while h5 stalls (e.g. cal +0.072 vs h5 +0.021): the binding limit is memorisation of the training split's layout families, not game count. lc1 composition (games up to 54687): 1,773 all-random library, 566 with 2 E5 fixed rows, 2,343 chooser games with all four seats from 189 rows (top rows used 100+ times) -- the chooser games invite memorisation.
Evidence for P3B-3: more games from the same layout pool do not scale a belief model; layout-family diversity (and held-out-family selection) does the work. "League data doubles the gain" (earlier message) was single-seed noise.

Reading: selection must be on h5 (split 1); cal rewards memorising split-0 layout families. Capacity hurts at this data size; small transformer < B7 A01 on B7 data alone, but +1,269 league games doubles h6 gain (+0.020 -> +0.041). Data (incl. league layout/opponent variety) is the lever.
DirectML runs are not bit-reproducible (s3-small vs s5-small same config: h5 +0.027 vs +0.023).
Context: P0b early signal DJ greedy beat HV11 15-0 (trunk); P3B may supersede B9 -- trunk says keep B9 as is.

## Step 1 (data): HV11 league dump
- tests/b7/fie/dump.cpp gained group "lc1" (v2 records, ids-based layouts, skips missing indices, .players sidecar). Exe build/b7/b9dump.exe.
- Queue build/queues/b9-dump-1.json: h6 regression (must be byte-identical to build/b7/raw/h6.json hashes) -> lc1-a (50000-51275).
- Regression PASSED (byte-identical); lc1-a = 1,254 games, 29,100 roots, HV3 1.638. Trunk merged 4abb8591 into main (dbd2c846). Generator now runs to 20,000 lc1 games (until ~03:00Z). Next lc1 batches every ~2,000 games (generator at ~3,000/h; check gaps: indices after the highest file are the running batch, do not dump them).
- lc1-a cache built (tests/b9/cache_lc1.py). Queue b9-dump-2: lc1-b = 51275-54687 dump+card+cache. Next: s6 small arm tr+lc1-a+lc1-b; then lc1-c etc. as generator advances (20,000 target ~03:00Z).

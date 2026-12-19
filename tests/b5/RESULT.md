# B5-0 result (2026-12-17; waves/confirm/anchor recorded by controller after the sub-agent session ended)

Candidate: frozen HV5 (cap 1496) playing self-chosen layouts (89 split-0 R1-R4 library rows, top 10% by the
`combined` chooser fitted on j0 HV3 self-play only); opponent seats keep library deals. Same binary both sides.

| step | deals | result |
|---|---|---|
| check | - | isolation 48/48 swaps identical, 27/32 visible controls change, chooser 40,000 repeats identical, 0 fallbacks |
| reproduction | split 2 5000-5015 | 32/32 games identical to frozen HV5 confirm2 rows |
| screen wave 1 | split 1 16000-16149 | 0.6783 +- 0.0248, 150 pairs, z 7.18 >= 2.91 -> CROSSED (waves 2-3 not run) |
| confirm | split 2 8000-8449 | 0.6711 +- 0.0144, 450 pairs, z 11.91 -> PASS (>= 0.53, z >= 1.645); about +124 Elo |
| anchor vs HV3 | split 1 15100-15249 | 0.695 +- 0.025, 150 pairs (HV5 library-dealt vs HV3: 0.550) |

Time (same locked games): confirm ms/move 146.3 vs 150.2 (ratio 0.974), nodes 1,503 vs 1,493; anchor ratio 1.053.
Manipulation: all candidate rows in chosen.txt (89 distinct used in confirm), all opponent rows in the split pool;
candidate layouts: 3 mines around the flag 75% (opponent 24%), marshal on the front row 78% (60%).

Caveats for the promotion decision (user's call; self-chosen layouts as a protocol is a user question):
- Opponents' belief and opening prior were fitted on library-dealt layouts; part of the gain may exploit that prior
  (the chosen set is skewed: mines around flag, marshal forward). Against a champion that also chooses layouts the
  gain will be smaller; against adaptive opponents (humans) a fixed set of 89 layouts is a predictability risk.
- Observed +0.17 exceeds the preregistered expectation (+0.06, range 0.53-0.60).

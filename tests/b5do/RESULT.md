# B5-DO result (2026-12-18, sub-agent b5do)

Candidate: frozen HV6 (clone of m1a.exe, b3-0, term v1-0-gbdt k 19.95, cap 1250) playing self-chosen layouts in
double-open: 89 split-0 R1-R4 library rows, top 10% by the `layout` rule (EB-shrunk per-layout seat score) of the
B5-0 chooser fitted on split-0 double-open self-play only (g3 HV1 1,998 + j2 HV6 5,992 games). Opponent seats keep
library deals. Same binary and instance on both sides.

| step | deals | result |
|---|---|---|
| reproduction | split 2 4000-4015 | 32/32 games identical to m1a.exe (build/s2/p.jsonl) incl. moves and nodes |
| chooser | split 0 only | cross-fit two-seat gain layout +0.142 (CI 0.106-0.180), combined +0.133, feature +0.104; 19/89 overlap with the four-dark list |
| checks | - | isolation 48/48 identical incl. repeat (44 with contacts), visible controls 30/32 changed, chooser 40,000 repeats identical |
| screen wave 1 | split 1 16500-16649 | 0.652 +- 0.026, 150 pairs, z 5.86 >= 2.91 -> CROSSED (waves 2-3 not run) |
| confirm | split 2 8500-8949 | 0.623 +- 0.015, 450 pairs, z 7.98 -> PASS; about +88 Elo |
| anchor vs HV1 | split 1 15250-15399 | 0.685 +- 0.025, 150 pairs (HV6 library-dealt vs HV1: 0.542) |

Expected (written before the screen): +0.114 (0.8 x cross-fit). Observed confirm +0.123.
Time (same locked games): ms/move ratio 0.940 (screen), 0.920 (confirm), 0.979 (anchor); nodes/move 1,238 vs 1,233.
Manipulation: candidate rows 100% in chosen.txt, opponent rows 100% in the split pool, one chosen fnv in all rows.

Caveats (same as B5-0): opponents' opening prior and b3-0 belief were fitted on library-dealt layouts, so part of
the gain may exploit that prior; against a champion that also chooses layouts, or adaptive humans, the gain will be
smaller and a fixed 89-layout set is a predictability risk. Self-chosen layouts as a protocol is the user's ruling.
Side finding: in one long process (about 60 games per thread) ms/move rose 6x at constant nodes; results are
unaffected (node budget), but long-batch timing from this clone is unreliable.

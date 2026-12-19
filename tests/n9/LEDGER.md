# N9 ledger (controller c04150) — double-open C1w: direct win leaf term in HV9

Goal quantity: paired score vs HV9 (HV6 + B5-DO chooser), both teams on chooser layouts. Prereg tests/n9/prereg.json
(written before any fit or game; amendment 1 before any scored game). Outputs (local only): D:/junqi-lab/build/n9/.

## Step 1: rows and offline gate (build/n9/gate.json; tests/c1w/fit.py unchanged)
- Rows: j2 HV6 self-play split 0 30000-35999, 6,000 games, 1,737,412 rows (868,706 pairs), HV6-aligned
  (build/c1/exdo.exe, b3-0 root belief), stride 1.
- v1-0-gbdt on the same rows: win xent 0.53318, over hand 0.487% (SE 0.062).
| form | win xent | vs v1 % (SE, lo95) | over hand % | lambda_cal |
| O | 0.52106 | +2.273 (0.152, +2.017) | 2.748 | 21.23 |
| S | 0.52053 | +2.372 (0.163, +2.098) | 2.847 | 22.62 |
- Gate (>= 0.64% and lo95 > 0): PASS. Form S (larger gain). Larger than four-dark C1w (+1.81%).
- Export: data/derived/hv2/n9-s1.model sha d2041bba..., b_hand 0.43914, reader vs LightGBM 1.8e-15;
  k = 0.5 x 22.6187 = 11.31 (k_centi 1131). Constants in tests/n9/config.json.

## Step 2: player and checks (exe n9a, then n9b with the cap parameter; HV6 sources restored by tests/b5do/build.py)
- Candidate = HV6 with Value v1-0-gbdt at k 0 and the direct term through HV6's own LeafHook (no HV6 source change).
- hookparity: HV6's own term routed through the hook reproduces HV6 on 256 j2 decisions: 256/256 identical.
- C++ r vs Python on 20,000 row pairs: max abs diff 0.0.
- check (n9a and n9b): isolation 48/48 (44 contacts), visible control 31/32, chooser 89 rows used, mirror 16/16.
- Dev gate, 500 decisions from HV9-vs-HV9 games on split 1 19250-19449 (no scored games):
| cap | changed | rate (SE) | ms ratio | nodes ratio |
| 1250 (= HV9) | 248/500 | 49.6% (2.4) | 1.236 | 1.000 |
| 1150 | 248/500 | 49.6% (2.3) | 1.140 | 0.926 |
- Amendment 1 (before any scored game): 1.236 > 1.20 -> time matching by the candidate's own cap; cap 1150 registered.
- Expected effect: E = min(2.2 x 2.372, 0.096 x 49.6) = min(5.2, 4.8) = +4.8 points >= 2.7 -> screen.

## Step 3: screen vs HV9 (split 1 18800-19249; waves of 150 pairs, each its own process)
| look | deals (split 1) | pairs | score +- SE | z (bound) | W/D/L games | ms/move cand / HV9 | time ratio | nodes/move | verdict |
| 1 | 18800-18949 | 150 | 0.5617 +- 0.0239 | 2.583 (2.91) | 147/43/110 | 109.1 / 99.7 | 1.094 | 1165 / 1226 | CONTINUE |
| 2 | 18800-19099 | 300 | 0.5517 +- 0.0166 | 3.106 (2.06) | 278/106/216 | 107.1 / 98.5 | 1.087 | 1154 / 1218 | CROSSED |
- Wave 2 alone (18950-19099): 0.5417 +- 0.0232. Stopped at the first crossing; 19100-19249 unused. Expected +4.8 pts,
  observed +5.2 (crude Elo +36).

## Step 4: split-2 confirmation 10450-10899, 450 pairs fixed (one process, as registered)
| deals (split 2) | pairs | score +- SE | z | W/D/L games | ms/move cand / HV9 | time ratio | nodes/move | verdict |
| 10450-10899 | 450 | 0.6200 +- 0.0138 | 8.719 | 482/152/266 | 158.1 / 165.6 | 0.954 | 1148 / 1214 | PASS (>= 0.53, z >= 1.645) |
- Screen and confirm differ by 0.068 (3.1 SE). Checked for process-history dependence: the first 16 confirm pairs
  (32 games) replayed in a fresh short process (exe n9c = n9b + a repro stage) give 32/32 identical move hashes;
  the HV6 sources hold no mutable shared state (only per-thread profiling counters). Treated as sampling variation
  between deal blocks; pooled 750 pairs 0.593. The long single process shows the known HV9-copy timing drift
  (ms/move ~160 vs ~100 in 150-pair waves); results are node-bound and unaffected.
- Promotion: double-open champion HV10 (archive/lab/hv10/final.json; local copy data/derived/hv10/) by the user's
  standing default; user may revoke. Not yet run: anchors vs HV6/HV1 (non-gating yardstick, F5).

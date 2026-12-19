# C2 result (offline gate, 2026-12-17; written by controller d11826 after the sub-agent session ended)

Card: D:/junqi-lab/build/c2/fit/card.json (dev split 1 13500-13899, 400 HV6 games, 7,553 roots, 177,487 pieces).
- Gain vs b3-0: per piece +0.0327 nat (CI 0.0302-0.0353), per decision +0.0426 (CI 0.0368-0.0484),
  last third +0.0549; confident errors 709 vs 950; ECE 0.028 vs 0.009.
- Permutation control gain 0.0025 (> 0.002 sentinel).
- Gates: O1_piece FAIL (0.0327 < 0.035), O1_decision pass, O1_errors pass, O1_permutation FAIL, O2 FAIL
  (expected 1.2 pt < 3.0).
- Verdict: no C++ port, no screen. Deal ranges used: split 1 13500-13899 (dev dumps only). Screen/confirm/anchor
  ranges (14000-14449, 7500-7949, 14950-15099) untouched.

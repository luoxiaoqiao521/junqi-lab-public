# B9 step 1: dump spec for HV11 league records (for trunk to schedule; CPU)

Purpose: more training data for the GPU belief net. B7's curve rose +0.018 nat from 1.2k to 4.6k games and had not saturated. Train only on the current champion's league (user ruling 2026-12-19), so the source is lc1 only, not j1 or MX1 (those contain older engines).

- Source: data/derived/fw1/lc1/g-*.bin (v2 Rec, tests/fw1/arena.cpp), HV11 league from deals 50000 onward.
- Tool: a "fw1" input path in tests/b7/fie/dump.cpp, or a copy at tests/b9/dump_v2.cpp. Keep replay()/observe_root/labels/Stride 8/offset hash verbatim. Change only how layouts are obtained: use arena.cpp's rebuild from ids/mode (E5 forward-bomb library rows, chooser games) instead of panel.deal(split,index).
- Belief inputs: identical to B7 (HV3 b3-1 column, the same FrozenParts), so the feature distribution matches build/b7/raw.
- Output: build/b7/raw/lc1-<a>.{x,y,keys,events} plus geometry, exact ROOT_DTYPE. Sidecar lc1-<a>.players holds int8[4] player codes per game, so arms can weight or filter by opponent type.
- Batches: first at about 2,000 games, then every additional 2,000. Run under cpu_lock with 28 workers (the dump currently asserts workers==32, so relax that), after the generator rests or between its batches.
- Checks: (1) regression: rerun h6 (hv2 records, deal layouts) through the new code path and require byte-identical output to the existing build/b7/raw/h6.*; (2) the existing mask/label expect_value checks; (3) the JSON summary line per dump (roots, pieces, hv3 NLL, thirds).
- Isolation: labels are written only by this referee unit; the GPU model reads .x/.keys/.events only.

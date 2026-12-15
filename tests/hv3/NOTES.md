# HV3 notes

HV3 keeps HV1's search and changes only the root belief, once per decision (`belief.h`).

## Pipeline (local data in `data/derived/`)

1. Self-play: `selfplay <dir> <split> <dark> <begin> <end> <workers>` (frozen HV1 vs itself; records in
   `data/derived/hv2/<dir>/`). Training: `g1` (split 0, 500 per mode, from HV2). Development: `h1` (split 1, 200 per mode).
2. Rows: `dump <dir> <dark> <begin> <end> 3 <workers> <out.f32>`; 160 floats per hidden piece and sampled
   decision (column 4 is the label, used only by `fit.py`). The committed dumper reproduces the rows the
   tested model was trained on bit for bit (checked on 3 games, 4,803 rows).
3. Fit: `fit.py <dark> 500 <out.lgb> <out.bin>` (multiclass, init score log HV1 row, early stopping on
   10% of training games). Refitting four-dark reproduces the tested model's structure (88 iterations,
   1,056 trees, 130,978 nodes); raw scores differ by at most 1.2e-12 (summation order).
4. Play: `arena play <split> <dark> <model.bin> <begin> <count> <workers>`; `arena check <dark> <model.bin> <cases>`
   runs the isolation test. `match.py` wraps HV2's preregistered GSPRT.

## Evidence (aggregates)

- Offline, development rows (log-loss on the true rank; HV1 -> HV3): four-dark 1.658 -> 1.607 (enemy
  division+ mid-game p_true 0.312 -> 0.343, partner 0.219 -> 0.267); double-open 1.596 -> 1.575.
- Development vs HV1: four-dark 60.9% (64 games), 61.0% (200 games on fresh deals); double-open 52.3% (64 games).
- Held-out four-dark: H1 at 120 deals, 57.5% (+52.5 Elo), 150.1 vs 142.0 ms per move.
- The tested build (scratch) labelled its side `hv2` in the ledger; the committed arena labels it `hv3`.
  Replaying deals 3000-3003 with the committed arena gives 8/8 identical games (result, plies, moves and
  nodes per side).
- More data: 1,198 training games (instead of 500) moved four-dark log-loss only to 1.598; not adopted.

## Diagnosis context (truth only in diagnosis runs; 32 development deals x 2 seatings)

- Exact identities of moved enemy pieces only: double-open 75.0%, four-dark 69.5%; all enemy pieces 96.1% / 95.3%.
- Confident errors: enemy division+ revealed, with 20% / 40% persistently swapped: double-open 75.8% / 71.1% (85.2% without swaps).
- HV1 probability on the true rank of enemy division+: unmoved 0.09, moved 4+ times 0.68 (double-open) / 0.54 (four-dark).

# Controller's independent draft (written before reading Gemini's round 1)

## Order and budget
1. A. OL1 end-to-end (budget 2h15)
   - Resume `build/queues/ol1-leaf.json` (dump ~10 min, train h32/h16 ~10 min). Signal: ensemble beats hand on dev leaves (CI excludes 0). If not, record and stop A.
   - Speed (<= 45 min of engineering): /arch:AVX2 build, all seeds in one first-layer pass, h16, distil the ensemble into one net. Target <= 2x decision time in the arena. Below 3x is allowed for Stage A only.
   - Stage A: 300 pairs vs HV3 on fresh split-1 deals (1600-1899), ms per move logged. >= 0.53: confirm with 900 games on 1900+. 0.50-0.53: record and stop. < 0.50: stop and run a mechanism probe (which phase loses).
2. B'. D09 reopened as a sharp item: a top-piece belief trained for decision points (budget 2h). D3 masks show enemy division+ is the most valuable class per changed move. Train truth labels at decision points, weighted by how much the move changes when that piece's identity is revealed. Offline: top-piece log-loss at decisions vs the HV3 rows. Then swap it into HV3's root belief and run Stage A.
3. Reserve 1h for the confirmation and the write-up. Do not start a new direction in the last 75 min.

## Hourly self-correction (ledger)
- Append one JSON line per run to the branch ledger: hypothesis, primary metric, value, SE, minutes, cumulative minutes for the direction, verdict, next step chosen from the pre-written map.
- Switch when any of these holds: two runs in a row without a >= 1 SE movement on the primary metric; the direction is over budget; the power needed for a decision exceeds the remaining time; the end-to-end check is still missing after 2 offline steps.
- Before each run, write a one-line pre-mortem: "if this comes out flat, the most likely reason is X".

## Must not
- Double data again on an offline metric before the screen. Reuse h1/h2 for selection. Grade against the judge. Rely on a single seed. Compare unequal time without saying so. Use relative exe paths. Run `git add -A`. Merge to main. Touch other worktrees. Kill processes by image name.

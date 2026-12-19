# Codex 6-hour run b7: beat the four-dark champion HV3 (brief v5: v4 + fast-iteration engine and stricter rules, user 2026-12-17)

The user explicitly authorised this 6-hour Codex run (overrides P63 and P20 for this run). Read AGENTS.md, ops/PRACTICES.md,
tests/hv3/NOTES.md and archive/lab/codex-6h/run/FINDINGS.md + JOINT.md first. Work only in `D:/junqi-lab-b7` on branch
`codex/b7-belief`; never merge to main, never touch other worktrees, never push. `data/` in the worktree is a junction to
`D:/junqi-lab/data` (read-only, except new game directories under `data/derived/hv2/`).

## Goal (the only thing that counts)
A four-dark player scoring >= 0.53 against frozen HV3 on fresh deals (promotion line); aim for 0.58. Verdicts, offline
losses and tools are not progress; a screened candidate is. You own the design within the rules below, and you iterate:
keep an internal champion (`internal_best` in the ledger) and try to beat it, offline, as many times as the time allows.

## Fast-iteration engine `fie` (user, 2026-12-17: "spot problems fast, iterate at extreme speed, and the engine must evolve with the algorithm")
Build it on the existing pieces (c6h dumper/trainer/inference, runq, h6, j0), in `tests/b7/fie/`, and use it for every
B7 iteration from the moment it exists. It is part of the candidate, not a side project: it is judged only by how much
faster and more trustworthy each B7 iteration becomes.

**KPIs (measured from the ledger, reported hourly):**
- K1 idea -> trusted offline verdict: target <= 8 min median (c6h baseline ~60-90 min per run) - a >= 10x speedup.
- K2 detection latency: every defect found during the run is caught by an automatic check within the same iteration.
- K3 historical defect corpus: 100% of the replayed defects below are flagged automatically.
- K4 proxy fidelity: the fast dev subset's deltas rank-correlate >= 0.9 with full-h6 deltas over the internal ladder.

**Components (build order; the first 4 within T0+60 min, nothing else may delay the first B7 probe past T0+75):**
1. Feature cache: dump once into memory-mapped arrays keyed by (encoder hash, games); incremental as j0 grows; never
   re-dump unchanged games.
2. Two-speed evaluation: a fixed fast dev subset (first 100 h6 games, chosen before any model exists) for every probe, and
   full h6 only for gates. Report game-clustered CI on both.
3. Diagnostic card, auto-written after every training run in <= 60 s, plus the ledger line (no manual ledger writing):
   total nll per piece and per decision; slices enemy/partner x rank class (flag, mine/bomb, engineer, low, mid, division+) x
   moved/unmoved x revealed-partially/unrevealed x game phase (first/middle/last third of the game, by real length);
   reliability (ECE) per slice; confident errors (p > 0.8 and wrong); per-seat expected-count deviation after Sinkhorn;
   `constrain` fallback rate; train/dev gap; latency estimate; delta vs `internal_best` and vs b3-1 with CI; the 3 slices
   that regressed most.
4. Sentinels (any hit stops the line - "andon" - until explained in the ledger):
   - data: record length from the header-defined move size (core/types.h Move = 2 bytes), sampled-ply distribution vs
     real game length (must cover all three thirds), generator dry run (1 game) before every batch, split/deal ranges
     disjoint from h6, 7000-7949 and the calibration block;
   - labels/leakage: a truth-shuffled-label control must score at chance; a model fed only observation columns must equal
     the production encoder's output; isolation check on every exported model;
   - numerics: non-finite gradients, row sums != 1, zero probability on the true identity;
   - drift: confident errors up > 2% or any slice worse by > 2 SE vs `internal_best` is flagged even if the total improves.
5. Regression corpus `tests/b7/fie/corpus/`: one replayable case per historical defect, each must trigger a sentinel:
   C0's 4-byte move size (ply sampling covered only the first 43% of games; 101/400 games dropped), the panel's stale
   generator (5 vs 6 arguments, all batches failed instantly), OL0d-style early stopping on training-split families,
   c6h's rising confident errors under a falling loss, belief.h's silent HV1 fallback when `constrain` throws, runq's
   per-case vs per-arm line count, and S2's 1.63x time ratio (equal-node screen passed, time rule failed).

**Evolution rule (how the engine grows with the algorithm):** every iteration logs stage times (dump, train, eval, port,
games) and, for every defect, when it was introduced and when it was caught. After every 3 iterations, the next engine
change (<= 15 min, measured before/after) goes to the largest of: the slowest stage, or the latest-caught defect (which
also enters the corpus). An engine change that does not measurably cut K1 or add a caught defect is reverted. Engine time
in total stays <= 75 min of the 6 h (about 1/5); it never grows by taking time from a candidate that is ahead of b3-1.
The engine persists in the repo so the next generation starts from it.

## Stricter rules for this run (in addition to everything below)
- Pre-register before each run (in the ledger, before launch): hypothesis, expected delta with source, kill threshold,
  minutes. No pre-registration -> the run does not count.
- 15-minute rule: a probe with no verdict in 15 min is killed and diagnosed, not extended.
- One change per iteration (attributable deltas); exceptions only for a fixed ensemble or calibration step.
- Any unexplained anomaly stops that line until a ledger line explains it; two unexplained anomalies close the line.
- STATUS file `D:/junqi-lab/build/b7/STATUS.md` rewritten at least every 30 min: current step, internal_best with its
  card, K1-K4, next 2 steps, blockers. The controller reads it and may send corrections.
- Never idle: when a line closes, take the next item in this order: route B; calibrated A+B ensemble; the data/cap case
  (learning curve); one engine improvement per the evolution rule; finally, if all else is closed, prepare (do not run)
  the late-game C0 resample with the fixed move size (C0 sampled only early/mid game; decisions.md 2026-12-17).

## What we know (verified by the controller)
- Only two levers were ever adopted: search architecture (saturated by compute) and learned belief (HV3: LightGBM residual
  over HV1's root posterior + per-seat Sinkhorn to the counts HV1 expects, root only). HV3 vs HV1 re-measured 0.549 +- 0.015
  (450 fresh pairs) for 0.051-0.072 nat -> conversion +0.7..1.0 point per 0.01 nat. Promotion needs ~0.035 nat over b3-1.
- Belief headroom (truth, diagnosis only): moved enemy pieces exact 69.5%, all enemy 95.3% vs HV1. In c6h's 5-move truth
  arms the largest value is enemy + partner *together* (+0.082 vs runner-up move; all enemy +0.053; enemy division+ alone
  +0.033; super-additivity +0.033): model the team jointly, do not weight the loss toward one enemy class.
- **Re-architecting the same static inputs is exhausted:** HV3's GBDT saturates (~0.069 nat over HV1); c6h's three-seat
  joint *PyTorch* net on 314 static columns (per-seat mean pooling, 3 seeds, 6 epochs, j0 1,600 games) gained only 1.15%
  (~0.019 nat) and its confident errors rose 85 -> 92; 200-pair screen 0.4875. A gain must come from **new information**.
- Reusable infrastructure (do not rebuild): c6h's dumper, trainer and C++ inference with parity 1.8e-7, tracked in your
  worktree under `archive/lab/codex-6h/run/` (`joint_model.h`, `joint_features.h`, `joint_dump.cpp`, `joint_train.py`,
  `joint_arena.cpp`, `build_leaf.py`; branch `codex/c6h-belief-ol1` ef102bf). The scratch search/player sources exist only in
  the main checkout: `D:/junqi-lab/build/scratch_voi/` (`player.h:183` HV3_MODEL, `player.h:303` NODE_SCALE, `arena.cpp`);
  your worktree has no `build/`. Isolation: `tests/hv3/arena.cpp check`. Put all outputs under `D:/junqi-lab/build/b7/`.
- Python with torch: `D:/junqi-lab/build/venv-train/Scripts/python.exe` (torch 2.4.1+cpu, 16 threads by default). The plain
  `python` has no torch.
- Closed or capped (do not reopen): coaching intents (C0 -0.022), hand rules and info terms, reply prediction (D15/D16),
  more nodes in hidden modes (D25), leaf value nets (OL1), hand-feature GBDT with more data.

## Design decisions (controller + Gemini; deviate only with evidence written in the ledger)
1. New information, at least one of: (a) each hidden piece's public event history (its moves, collisions and visible
   outcomes, attacks on it, waits; the last K~8-12 events or a summary learned by a small sequence encoder); (b) the exact
   per-seat 25-piece inventory including dead hidden pieces (Sinkhorn to exact counts instead of HV1's expected counts; true
   identities of dead pieces may be auxiliary *training labels* only); (c) pairwise interaction edges between pieces
   (attacked/was attacked/exchanged/adjacent/rail threat) across seats. Tokens are pieces (N <= 100), not plies.
2. Route A first, carried through to 5k + calibration + slices; route B only if A fails its 1.6k probe or plateaus below
   the gate (or, after A passes, as an ensemble partner). A = relational transformer over piece tokens with (a)-(c),
   residual over log HV3 (or HV1) row, exact-inventory Sinkhorn; B = per-piece GRU/1D-CNN event encoder + bilinear pairwise
   layer. Params <= 600k, d <= 128, <= 3 layers. Ensembles (seeds or A+B) only if inference stays <= 20 ms per decision.
3. Data: j0 is being filled to 5,000 HV3 games by the controller right now (generator `c6_jplay.exe`, indices 11000-14399,
   4 batches of 850, ~45 min; they interleave with your jobs through the CPU lock). Fixed epochs, **no early stopping**.
   Calibration (temperature, HV1 keep) only on the fixed block j0 9400-9799, which never enters training; learning curve on
   the rest at ~1.2k / 2.8k / 4.6k games. **Never tune on h6.** More than 5,000 games
   only if 3.2k -> 5k gained >= 0.008 nat and the fitted limit is >= 0.040 nat; then one batch of <= 3,400 (~45 min).
4. Inner loop and kill rules: a new route or variant first gets a 1-seed probe at 1.6k games (<= 15 min). Drop it (after at
   most one debug round) if it beats b3-1 by < 0.018 nat, trails `internal_best` by > 0.010 nat, or two consecutive changes
   move it by < 1 SE. Always print, next to total nll: enemy division+ slice, partner slice, and the confident-error count
   (p > 0.8 and wrong).
5. Offline gate on h6 (400 HV3 games, split 1 4400-4799; final judgement only): >= 0.035 nat below b3-1 both per piece and
   per decision (game-clustered CI), confident errors <= b3-1 + 2%, estimated latency <= 20 ms per decision.
   Best result in [0.025, 0.035): **no screen**; spend the remaining time on slice attribution and the data/cap case.
6. Port only the gate winner to C++ (extend c6h's inference). Micro-gates before any game: parity max prob diff < 1e-4 on
   >= 100 roots; isolation (truth swaps give identical output, plus a positive control that changes moves); move-change
   rate vs HV3 >= 5%; `root.constrain` fallback rate 0 (belief.h silently reverts a seat to HV1 when it throws; dead hidden
   pieces can never be the flag, tests/do1/model.h:103); 64-game timing with ms ratio <= 1.20 vs HV3 (user's promotion rule; S2 tonight failed this at 1.63x).
7. Screen: split 1 deals 7000-7449, teams swapped, equal nodes, 3 waves 150/300/450 pairs, O'Brien-Fleming one-sided
   alpha 0.05 (z ~ 2.91/2.06/1.68), non-binding futility (150 pairs < 0.50, 300 pairs < 0.515). Set runq `lines` to 2 x pairs.
   If it passes with time left: a second, different candidate (calibrated ensemble or route B) on deals 7500-7949.
8. Not in this run: belief recomputed inside the search tree (~3,100 leaves per decision; any per-node net breaks the 1.2x
   time rule), mixed-opponent pools, double-open, B7-0 particle posterior (fork f5ce4f).

## Time fences (T0 = your start)
- T0 -> +35 min: baseline reproduction (b3-1 and HV1 nll on h6 and on the split-0 fold), encoder/dumper for (a)-(c),
  first dumps (1.6k games).
- +35 -> +210: offline internal ladder (route A deep; B only by the rule in decision 2; learning curve as j0 fills). Two seeds in parallel with
  `OMP_NUM_THREADS=16` each. Checkpoint models (.pt + metrics JSON) at least every 2 runs.
- +210: offline exploration freezes, whatever the state. +210 -> +270: port + micro-gates. +270 -> +330: screen.
- +330 -> +360: no new heavy runs; close-out.

## Hard constraints (non-negotiable)
- Red line 5: the player sees only its own Observation/History; truth only as a training label or in a marked diagnosis.
- Fresh deals; fixed, preregistered sample sizes; never add samples after seeing a result.
- Every heavy job is a runq queue in `D:/junqi-lab/build/queues/b7-*.json`, run with `python D:/junqi-lab/tools/runq.py`
  (absolute paths in cmd/out/inputs; the main checkout's runq resolves relative paths against D:/junqi-lab) through the CPU lock, <= 60 min, with question,
  decides map, and power with `expected` and its source. Do not edit `tools/`.
- Before each costly step write its expected effect (with source) and the effect it needs; never screen a candidate whose
  expected effect is below what the screen can detect.
- Ledger `D:/junqi-lab/build/b7/ledger.jsonl`: one line per run (hypothesis, expected effect, metric, value, SE, minutes,
  verdict, next step, internal_best). Stage named paths only; never `git add -A`; `pwsh tools/check.ps1` under pwsh; kill
  by PID with /T only.

## Deliverables
`docs/REPORTS/b7.md` in format R: what you built and why, the internal ladder, learning curve, offline numbers vs b3-1 by
slice, isolation and timing, screen result, what you closed and why, resume commands, and a ladder row (gain in Elo, lever)
for each screened candidate. Commit named paths on `codex/b7-belief`; leave build outputs in place. Promotion is the user's.

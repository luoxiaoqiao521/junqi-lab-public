# Codex 6-hour run b7: beat the four-dark champion HV3 (brief v7: v6 + design-defect fixes, 2026-12-17)

The user explicitly authorised this 6-hour Codex run (overrides P63 and P20 for this run). Read AGENTS.md, ops/PRACTICES.md,
tests/hv3/NOTES.md and archive/lab/codex-6h/run/FINDINGS.md + JOINT.md first. Work only in `D:/junqi-lab-b7` on branch
`codex/b7-belief`; never merge to main, never touch other worktrees, never push. `data/` in the worktree is a junction to
`D:/junqi-lab/data` (read-only, except new game directories under `data/derived/hv2/`).

## Goal (the only thing that counts)
A four-dark player scoring >= 0.53 against frozen HV3 on fresh deals (promotion line); aim for 0.58. Verdicts, offline
losses and tools are not progress; a screened candidate is. You own the design within the rules below, and you iterate:
keep an internal champion (`internal_best` in the ledger) and try to beat it, offline, as many times as the time allows.

## Fast-iteration engine `fie` (user, 2026-12-17: "spot problems fast, iterate at extreme speed, and the engine must evolve with the algorithm"; reviewed by Gemini)
Build it on the existing pieces (c6h `joint_*` code, runq, j0, h5), in `tests/b7/fie/`, and use it for every B7 iteration
from the moment it exists. It is part of the candidate, judged only by how much faster and more trustworthy each B7
iteration becomes. Measured baseline: c6h's offline fit took 1.7 min (dump 36 s, 3-seed fit 47 s, score 6 s); the slow
part is that every feature change needs a new C++ dump. So the engine's core is to remove re-dumps.

**Core: immutable raw trajectory dump.** One C++ pass per game (incremental as j0 grows) exports, per decision and seat
view: each hidden piece's public event stream, dead-piece masks, raw pairwise interaction edges, HV1 and HV3 root
posteriors, the real game length, and (referee side, separate file) the true identities. All feature engineering and the
A/B architecture work then happen in Python on these arrays with **zero re-dumps**. Before the first training run, a
**causal-prefix test**: re-export a game truncated at ply t; its rows for ply t must be byte-identical to the full-game
export (catches future-move and dead-piece truth leaks, the most dangerous B7 defect).

**Dev sets.** Probes and the internal ladder: h5 (split 1, 2400-2799, 400 HV3 games). h6 (4400-4799) is touched once per
candidate, for the gate only. j0 9400-9799 is the calibration block, never trained on.

**KPIs (in STATUS.md, updated at the end of every iteration):**
- K1: wall time of the standard probe (1.6k games, 1 seed, train + h5 eval), counted from lock acquisition: <= 6 min.
- K2: feature/architecture change -> verdict without any C++ rebuild or re-dump: yes for every change after the raw dump.
- K3: the hard checklist below passes on every exported model (count of misses must be 0).

**Diagnostic card (auto-written with the ledger line after every run, <= 60 s; no manual ledger writing):** total nll per
piece and per decision with game-clustered CI vs b3-1 and vs `internal_best`; 6 marginal slices only: enemy, partner,
division+, moved, unmoved, last third of the game (by real length); ECE overall; confident errors (p > 0.8 and wrong);
train/dev gap. Drift alarm only at > 3 SE on a slice or a significant rise in confident errors.

**Sentinels (a hit stops the line until a ledger line explains it):**
- data: move size from core/types.h (Move = 2 bytes; C0 used 4 and sampled only the first 9-43% of each game, dropping
  101/400 games); sampled decisions must cover all three thirds of real game length; a 1-game dry run before every
  generator batch (the panel once called a stale generator and all batches failed instantly); deal ranges disjoint from
  h5, h6, the calibration block and 7000-7949;
- leakage: causal-prefix test (above); feature-permutation control (fix base and labels, permute the non-base features:
  the residual must stay within base +- 0.002 nat - a truth-shuffled label control does not work on a residual over a
  support-restricted base);
- numerics: non-finite gradients, row sums != 1, zero probability on the true identity.
- At the C++ port only: `root.constrain` fallback rate 0 (belief.h silently reverts a seat to HV1 when it throws; dead
  hidden pieces can never be the flag), isolation on the exported model, parity, ms ratio <= 1.20 (S2 passed its
  equal-node screen at 1.63x and failed the time rule).

**Evolution rule:** every iteration logs stage times. Whenever a stage exceeds 3 min twice, the next engine change
(<= 15 min, timed before/after) targets it; a change that does not measurably cut that stage is reverted. Every defect
caught late becomes a new sentinel. Engine time in total <= 45 min before the first probe and <= 75 min overall; it never
takes time from a candidate that is ahead of b3-1. The engine stays in the repo for the next generation.

## Stricter rules for this run (in addition to everything below)
- Pre-register before each run (in the ledger, before launch): hypothesis, expected delta with source, kill threshold,
  minutes. No pre-registration -> the run does not count.
- 15-minute rule, counted from CPU-lock acquisition: a standard probe with no verdict in 15 min is killed and diagnosed,
  not extended (full learning-curve points may take up to 40 min).
- One change per iteration (attributable deltas); exceptions only for a fixed ensemble or calibration step.
- An unexplained sentinel hit stops that line until a ledger line explains it; two unexplained hits close the line.
- STATUS file `D:/junqi-lab/build/b7/STATUS.md` rewritten at the end of every iteration: current step, internal_best with
  its card, K1-K3, next 2 steps, blockers. The controller reads it and may send corrections.
- First hour: 0-15 min reproduce the b3-1 baseline on h5 and extend `joint_dump.cpp` into the raw dump; 15-30 causal-
  prefix test, dump j0 (what exists) and h5; 30-45 card, auto-ledger, sentinels; 45-60 first route A probe.
  This replaces the first fence below.
- Never idle: when a line closes, take the next item in this order: route B; calibrated A+B ensemble; the data/cap case
  (learning curve); one engine improvement per the evolution rule; finally, if all else is closed, prepare (do not run)
  the late-game C0 resample with the fixed move size (decisions.md 2026-12-17).

## Design-defect fixes (v7; found by the controller after the S2 checks - these override anything below)
- **The node budget never binds.** HV1 searches ~1,800 nodes per move against a 65,536 budget; the binding limit is the
  profile's `cap` (four-dark `long_dark` 1930, double-open `even_open` 2000). `NODE_SCALE` therefore changes nothing
  (tonight's two "same-time" S2 checks were void). "Equal nodes" in a screen means equal search settings; to equalise time
  use `OPT_CAP`/`OPT_WIDTH`/`OPT_DEPTH`, never `NODE_SCALE`.
- **Time is measured only while your job holds the CPU lock alone**, from the same games (per-move ms both sides). Under
  outside load the ratio compresses (S2: 1.61 unloaded vs 1.22 loaded at identical node counts). Report nodes per move
  next to ms. The controller runs no CPU work outside the lock while you screen.
- **Selection vs confirmation splits.** Split 1 is for selection and screens (h5, h6, 7000-7949). Every promotion so far
  was tested on split 2 (HV1 0-447, HV2 2000-2199, HV3 3000-3199). If your split-1 screen crosses its bound and time
  remains, run the confirmation on split 2 deals 5000-5449 (450 pairs, fixed sample, same rules); otherwise leave it
  prepared as a queue file. Promotion stays the user's call.
- **Anchor check (non-transitivity, plan v2 §3.4):** a passing candidate also plays 150 pairs vs HV1 (split 1 deals 8500-8649;
  8000-8449 is the controller's S2c, 9000-9239 rq3, 9500-9949 JB); it must score at least HV3's 0.549 - 2 SE (~0.50). Lower -> report as HV3-specific.
- **Conversion is extrapolated:** +0.7..1.0 pt per 0.01 nat was measured from HV1 -> HV3 (one point, M1). Gains over
  b3-1 may convert worse (diminishing returns); the screen decides, never the offline number.
- runq now supports `lines_per` (rows per counted input line, e.g. arms per case) next to `lines_of`.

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
  the main checkout: `D:/junqi-lab/build/scratch_voi/` (`player.h` lines 183 HV3_MODEL and 303 NODE_SCALE, `arena.cpp`);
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
   4 batches of 850, ~45 min; 2,450 on disk at brief time; they interleave with your jobs through the CPU lock). Fixed epochs, **no early stopping**.
   Calibration (temperature, HV1 keep) only on the fixed block j0 9400-9799, which never enters training; learning curve on
   the rest at ~1.2k / 2.8k / 4.6k games. **Never tune on h6.** More than 5,000 games
   only if 3.2k -> 5k gained >= 0.008 nat and the fitted limit is >= 0.040 nat; then one batch of <= 3,400 (~45 min).
4. Inner loop and kill rules: a new route or variant first gets a 1-seed probe at 1.6k games (<= 15 min). Drop it (after at
   most one debug round) if it beats b3-1 by < 0.018 nat, trails `internal_best` by > 0.010 nat, or two consecutive changes
   move it by < 1 SE. Always print, next to total nll: enemy division+ slice, partner slice, and the confident-error count
   (p > 0.8 and wrong).
5. Offline gate on h6 (400 HV3 games, split 1 4400-4799; touched once per candidate, final judgement only; probes use h5): >= 0.035 nat below b3-1 both per piece and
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
- T0 -> +60 min: see 'First hour' above (raw dump, causal-prefix test, card, first probe).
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

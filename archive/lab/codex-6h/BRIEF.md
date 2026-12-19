# Codex 6-hour continuous run: brief (controller 777cad, after two rounds with Gemini)

The user explicitly authorised a 6-hour continuous Codex run. For this run that overrides P63 (no Codex workers) and P20 (multi-hour runs only on explicit instruction). Read AGENTS.md, ops/PRACTICES.md and this brief first. Work only in your own worktree on branch `codex/c6h-belief-ol1`, based on current main. Never merge to main, never touch other worktrees, never push.

## Hard rules (mechanical where possible)
- **Step -1 (<= 15 min): deadline guard in your branch's `tools/runq.py`.**
  - Read `build/c6h/session_budget.json`, written once at T0 with fields `b1_end`, `b2_end`, `hard_stop` (T0+150, T0+330, T0+330 min).
  - Refuse any queue whose `now + budget_minutes` passes the current block end. Exit with `BLOCK_EXPIRED`.
  - Add one test to `tests/inv/run_queue.py`.
- **All heavy compute goes through runq queue files in `build/queues/`.** Each needs a question, a decides map that covers every outcome, power, and a budget of at most 60 min. Use absolute or repo-relative executable paths. Use 32 threads per wave.
- **Ledger.** After each run, append one JSON line to `build/c6h/ledger.jsonl` with these fields: hypothesis, pre-mortem ("if flat, most likely because X"), primary metric, value, SE, minutes, cumulative minutes in the direction, verdict, and the next step taken from the decides map. No ledger line, no next queue.
- **Fixed samples.** Never add samples to a run whose result you have seen (P28). Confirmations use fresh deals.
- **Truth.** Truth is used only as a training label or in a marked diagnosis (P24). Rerun the isolation tests before any leaf or belief swap (P56).
- **Staging and processes.** Stage only named paths; never `git add -A`. Run `check.ps1` under pwsh only. Never kill processes by image name; use the PID with /T.
- **Failed gates.** Record a failed gate. You may advance past it only if the overall evidence is positive, and you must write the deviation in the ledger (user rule).

## Hourly self-check (5 min; write it into the ledger)
1. **Direction budget.** Runs and hours used against 3 runs / 3 hours (P79).
2. **CPU.** Threads in use against 32; no orphan processes or stale locks.
3. **Power and data hygiene.** n is at least (2·sd/effect)² using the sd measured in code; deals are fresh; seeds are at least 3 and fixed epochs, or the deployed seed count; no reuse of h1/h2/h3 for selection.
4. **Baselines and alignment.** Compare against the actual champion component (the hand evaluation `do1::evaluate`, HV3), never against judge agreement (P23). Training and inference use the same encoder.
5. **Switch immediately if any of these holds:**
   - the block deadline has passed;
   - two runs in a row moved the primary metric by less than 1 SE;
   - a cheap gate failed;
   - the power needed exceeds the time left;
   - a run is past 55 min with no verdict;
   - two design counterexamples in the same item (P46).

## Block 1 (T0 to T0+150 min): OL1 end-to-end (outcome-trained leaf value in four-dark HV3)
State: sources in `build/scratch_voi/` (snapshot in `archive/lab/hv4-scratch/`: `leafnet.h`, `ol_leaf.cpp`, `ol_fast.py`, `ol_check.cpp`, `ol_arena.cpp`, plus `player.h` and `search.h` hooks). Builds use `python build/scratch_voi/build.py <stem> <new_tag>`. The paused queue is `build/queues/ol1-leaf.json` (4 dump jobs partial). Measured: 3,100 leaf evaluations per decision, hand evaluation 1.3 µs, search 90 ms per decision. C++ matches numpy to 5e-7. 2 seeds × 32 hidden cost 25.6 µs *without* encoding.

**Step 0 (<= 25 min, before any dump or training)**
- Benchmark encode (`LeafEnc::encode`) + inference per leaf on existing rows, using dummy weights of the deployable shape.
- If it costs more than 29 µs, do one timeboxed optimisation: `git tag pre-opt`, then 20 min on AVX2, a single-pass first layer over all seeds, and a smaller hidden layer.
- Still over 29 µs at minute 25: revert to the tag, record `GATE_SPEED_FAIL`, and go to Block 2.
- Fix the deployable shape (seeds × hidden) here.

**Run 1 (<= 45 min)**
- Resume the leaf dump and train the *deployable* shape: 3 seeds if they fit, with fixed epochs and no early stopping. OL0d showed early stopping on training-split layout families caused the seed instability.
- Gate: on dev leaves, at least 1.5% lower log-loss than the hand logistic, with CI excluding 0. Fail: record and go to Block 2.

**Run 2 (<= 55 min)**
- Checks first: isolation test with the leaf net, and a move-change rate of at least 5% at real decisions (P32).
- Then a fixed 300-pair screen against HV3 on fresh split-1 deals 1600-1899 with `ol_arena`, reporting ms per move for both sides.
- Outcomes:
  - below −1 SE: close D14;
  - within ±1 SE, or raw in [0.53, 0.55) but below 0.53 after shrinkage: record and switch, no confirmation;
  - at least 0.53 after shrinkage, or raw at least 0.55: go to Run 3.

**Run 3 (<= 50 min):** confirmation with about 450 fresh pairs (deals 1900+).

## Block 2 (T0+150 to T0+330 min): stratified belief headroom, then one prototype

**Run 1 (<= 50 min), diagnosis only**
- First generate 400 fresh four-dark split-1 games (`sd1.exe`, a new directory `h4`, deals 2000-2399), then sample 500 decisions. Do not reuse the D3 cases.
- Five-move oracle arms, each run with `ct5.exe` and `TRUTH_SUB=1 FOLLOW=4 FOLLOW_TRUTH=1 VOI_MASK=<m>`:

| Mask | Truth given |
|---|---|
| 1 | enemy all |
| 2 | partner all |
| 0 | enemy and partner together, to test whether truth about both adds more than each alone |
| 5 | enemy division and above |
| 6 | enemy moved pieces exact |
| 3 and 4 | enemy flag; enemy mines and bombs |

- A `RUNNERUP=1` arm on the same decisions gives the chaos baseline.
- Score every arm *unconditionally* over all 500 decisions: unchanged decisions count 0. Report the change rate too, and pair every comparison on the same decisions.
- Decision map:
  - **Partner or the joint arm wins.** The top arm is at least +0.04 over the runner-up, and it leads the second arm by at least 1 SE paired: build the prototype for it. For the joint arm, also report super-additivity: (0) − (1) − (2).
  - **NAME-025 race.** The top arm is in [+0.02, +0.04), or the top two are within 1 SE: build the prototype for the cheapest arm above +0.03, if any. Otherwise write the attribution report and stop.
  - **All arms below +0.02:** write the attribution report and stop.
- Prototype recipes:
  - **Partner (2) or joint (0):** a partner-identity or team-joint belief model.
  - **Enemy division+ (5):** a top-piece belief head.
  - **Moved pieces (6):** a moved-piece identity model.
  - **Flag, mines and bombs (3 and 4):** a flag/mine localisation head.
  - All of them train on truth labels *unweighted*, or weighted only by observable criticality such as the root value margin. **Never weight by a truth-conditioned move change**: that biases the posterior toward pieces that flip moves.

**Runs 2-3 (<= 110 min): prototype and offline gate**
- The offline gate has two parts:
  - lower log-loss on the "truth changed the move" evaluation slice;
  - no regression worse than +0.5% on unchanged decisions.
- If it passes, check the move-change rate (at least 5%), then run a fixed 200-pair screen against HV3 on fresh deals.

## Block 3 (T0+330 to T0+360 min): close-out
- No new heavy runs.
- Run `python tools/runq.py check` on every output.
- Run `pwsh tools/check.ps1` if any tool or test changed.
- Write `docs/REPORTS/c6h.md` in format R, including the ledger summary, what was capped or closed and why, and the resume commands.
- Commit named paths on your branch.

## Not in scope
- D23 layouts: blocked by the pending layout rules R1-R5.
- D21 partner protection as a hand-written term: D05 is closed.
- Pure speed work in hidden modes: D25/D26 are capped.
- GSPRT or two-stage early stopping: Q3 is pending with the user.
- Cloud anything: Q6 is pending.
- Human game records: D19 needs its own plan.

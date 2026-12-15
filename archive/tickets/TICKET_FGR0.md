# Ticket FGR0 `fgr0-flag-loss-study`: why the forge produced nothing — flag-loss classes, a tactics suite, a stave battery and a test design that can see small gains (brief format 2)

Curriculum: stage 1 (full visibility), and the method carries over to every stage. Forge cycles 3 and 4 were empty. The user's direction: find out why there were no results and where the problems occur, fix them, and attack from several angles instead of one ("barrel effect"); confirm the direction cheaply before investing. Full-visibility opponents for all strength tests are now the strongest model of the previous stage (forge champion `v51pack`); both seats of a team use one model; rules unchanged (v2). A second opinion (Gemini, scrubbed packet) reviewed this plan; its corrections are adopted below. This ticket must produce its deliverables whatever the strength outcome: every item ends in a table, a suite or a metric, not in "accepted / rejected".

## 依据

- 原生打印 the flag-loss diagnosis records of forge cycle 4 (1,167 captures; 153 provably defendable, 383 delay-only, 232 already lost, 399 undecided within budget): `data/derived/forge/rv2-hour4/defences.jsonl`, `data/derived/forge/rv2-hour4/flags.jsonl`, `data/derived/forge/rv2-hour4/analysis.jsonl` CONTROLLER_PROVISIONED.
- 原生打印 the diagnosis code to extend: `tests/forge/flag_loss.h`, `tests/forge/flag_loss.py`.
- 原生打印 the cycle-3 and cycle-4 retrospectives: `docs/REPORTS/fg-cycle3-empty-retro.md`, `docs/REPORTS/fg-cycle4-empty-retro.md`.
- 原生打印 the forge champion and its search: `tests/forge/search.h`, `data/derived/forge/facts.md` CONTROLLER_PROVISIONED.
- The existing forced-win prover and its budget parameters「const auto claim=tactical::analyze(state,rules,{5,250000});」：`sim/main.cpp:40`.

## 待测

- Whether every one of the 1,167 records can be replayed to its position (seed, deal, ply): step 0 counts; unreplayable records are listed and excluded.
- Cost of a deeper judge on the 232 already-lost cases, per case; if the whole set exceeds 20 minutes, sample uniformly and report the sample size.

## 设计选择

- A1, defendable (the 153 only): at the last defendable move, record the defence that existed (block a railway line, recapture, move a guard, use a bomb, use an engineer) and why the champion missed it (the champion's score gap between its move and the defence; the depth at which the defence becomes visible). Cluster into defence motifs with counts and three replayable examples each. Build a **tactics suite**: position + correct defence, verified by a deeper search; split by deal into a development half and a held-out half (held-out sealed).
- A1b, delay-only (the 383): the same extraction, reported separately (motifs and the plies gained by the best delay); not mixed into the pass/fail suite.
- A2, already lost (the 232): one objective metric per case — how many moves before the capture the champion's static evaluation (and, separately, its search value) first showed danger to that flag — plus a short operational case study on 30 uniformly sampled cases: the earliest move after which the flag could no longer be held (deeper judge, both partners' moves considered), described in board terms (key defender traded, railway line opened, partner moved away, tempo race lost, bomb used elsewhere). The case study is a hypothesis source, not a gate.
- A3, undecided (the 399): first measure **soundness** of two targeted methods on the 153 + 232 positions whose answer is known (false proofs and false disproofs counted): (a) flag-threat extensions inside the existing alpha-beta (extend moves that create or answer a flag threat, bounded); (b) a two-sided flag-race solver (both teams' shortest attack and block distances, with blockers). Only a method with zero false proofs on the known set is then run on the 399 at equal nodes against plain search; report the resolution rate.
- A4, stave battery and test design: one cheap metric per stave — speed (nodes/s, depth at budget, fixed nodes versus fixed time), evaluation accuracy (static evaluation versus deep-search value agreement on held-out positions), tactics (suite pass rate at the champion's budget), flag-danger horizon (A2's metric), test power. Simulate the power of the current screen at true +10/+20/+30 Elo, and specify a test design for small gains (bundling candidates with positive estimates and testing the bundle at 0/+20; accumulating confirmation across cycles), with its simulated error rates.
- Opponents: the champion `v51pack` is the full-visibility opponent for any game this ticket plays (A3 does not need games); v3 and V4 remain no-regression anchors only.

## 小规模试验

- Not a strength gate. Deliverables are counts, motif tables, a suite and metrics. Unit (尺度): counts and rates with 95% intervals clustered by game. δ for the A3 resolution-rate comparison: 10 percentage points; "明确" = interval excludes zero difference or lies within ±δ/2. 预测 is not needed beyond step 0 cost; 停票 after step 0 only if records cannot be replayed.

## 约束

- C14 and C15: no product change; the targeted methods are measured, not deployed. C20: all hindsight (deeper judge, known answers) is a diagnostic column only.
- Red line 8: no layouts or records printed; replay identifiers only (deal, team, ply, position hash).
- Each run at most 60 minutes of compute, in blocks of at most 20 minutes; no product or core change; do not touch `tests/bl10`.

## 做什么

0. Replay census and costs; report conflicts once.
1. A1 and A1b; the tactics suite with its held-out half sealed.
2. A2 metric and case study.
3. A3 soundness, then resolution on the 399.
4. A4 battery and test-design simulation; `docs/REPORTS/fgr0-flag-loss-study.md` with a ranked list of the weakest staves and the next three candidates, each tied to a measured motif or metric.

## 验收（预登记）

1. Every deliverable of A1, A1b, A2, A3 and A4 exists with counts, intervals and replayable examples; the suite's held-out half is sealed and hashed.
2. The next three candidates each cite the motif or stave metric they target and its frequency.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: defences and turning points consider both partners' moves; eliminations by the rules core. Collisions and flags: motifs include bombs, mines and railway lines; flags revealed under rules v2 are known. Caches: none.

## 门的盲区

- The suite measures short-horizon defence; it cannot measure long-horizon operational play (A2's case study only suggests hypotheses).

## 范围

`tests/fgr0`, `tests/verify/fgr0-flag-loss-study.py`, `docs/TICKET_FGR0.md`, `docs/REPORTS/fgr0-flag-loss-study.md`, `ops/tasks/fgr0-flag-loss-study.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`; outputs in `data/derived/fgr0/` CONTROLLER_PROVISIONED.

# Ticket FG2 `fg2-funnel-cycle5`: a cheaper, more sensitive testing funnel, then forge cycle 5 on FGR0's three measured candidates (brief format 2)

Curriculum: stage 1 (full visibility); the funnel serves every stage. FGR0 (merged) showed why cycles 3-4 were empty: the weakest stave is short-range defence and depth (the champion scores its own move above the existing defence in 147 of 153 defendable positions; 104 need more depth than it searched; at 20k nodes it solves 0 of 30 sealed puzzles, at 100k it solves 26 of 35 development puzzles), and the quick screen accepts a true +20 Elo gain only 17.6% of the time. The user asked to compress testing time while keeping it valid (one hour is a ceiling, not a target) and to attack from several angles. Full-visibility opponent: the forge champion `v51pack`; both seats of a team use one model; rules v2.

## 依据

- 原生打印 FGR0's tables, the sealed puzzle set and the power simulation: `tests/fgr0/RESULTS.md`, `archive/reports/fgr0-flag-loss-study.md` CONTROLLER_PROVISIONED; per-item data in `data/derived/fgr0/` CONTROLLER_PROVISIONED (sealed set SHA-256 ff93d4342d9d65052077802d43e758c23d08368b0ae98628b487701a49ed960a).
- 原生打印 the forge (champion, streaming arena, entry gate, sentinels): `tests/forge/forge.py`, `tests/forge/stream.py`, `tests/forge/search.h`.
- 原生打印 the evaluator's divergence-point paired mode used for the bomb rule (847 changed roots reproduced): `tests/ev/run.py`, `docs/EVALUATOR.md`.

## 待测

- Whether divergence-point paired continuations reach the same verdict as whole games on known effects: the sentinel node doubling (+107.5 Elo measured) and the same-player control (exactly zero). Step 0 runs both; if the funnel disagrees with whole games on either, stage 2 is dropped and the receipt says so.
- Samples saved by stage 2 versus whole games at equal error rates on the doubling sentinel.

## 设计选择

- Funnel, each stage cheaper and required before the next, with caps:
  - Stage 0 (cap 2 min): Elo ceiling from arithmetic = trigger share × plausible gain per changed move; stop if below the screen's resolution.
  - Stage 1 (cap 3 min): on 200 positions, change rate and node cost; plus the development puzzle pass rate (35 puzzles) at the champion's budget. The sealed 30 are run only at the end of the ticket, once.
  - Stage 2 (cap 10 min): divergence-point paired continuations (both moves continued by the champion), on fresh library deals.
  - Stage 3 (cap 20 min): whole-game screen `SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=150`, with a futility stop (estimate below -20 Elo after 20 deals).
  - Stage 4: FGR0's bundled cross-cycle confirmation at 0/+20 for screen survivors and for small positive candidates (simulated power 71.7%, false positive 2.5%).
- Racing across candidates: all candidates start at a small sample; the worse half is dropped and the sample doubles for the rest.
- Cycle-5 candidates (FGR0's, each tied to a measured pattern; each first checked for false triggers on same-phase won games): (1) one extra ply of verification for quiet moves that move a guard toward the flag (38/153); (2) re-check bomb moves by survival gain (32/153); (3) move ordering with "a reachable railway line is cut" (26/153).
- Report every stage's verdict and time; an empty cycle must state which stage stopped each candidate and why.

## 小规模试验

- Unit (尺度): game score per deal in Elo; puzzle pass rate in counts. δ = +20 Elo for stage 4, +60 for stage 3. "明确" = a sequential boundary is reached within the cap. Step 0 is the pilot: it 预测 the funnel's sample savings from the sentinels; 停票 after step 0 if the funnel disagrees with whole games on a sentinel.

## 约束

- C14: candidates keep leaf evaluation and capture extension; C15: full visibility only. C20: puzzles' correct answers are verified by deeper search and used for diagnosis and gating, never as player input.
- The sealed 30 puzzles are opened once, at the end, and reported as such.
- Each run at most its stage cap; whole ticket at most 60 minutes of compute per cycle; no product or core change; do not touch `tests/bl10`.

## 做什么

0. Sentinel agreement of stage 2 with whole games; sample savings; report once.
1. Implement stages 0-4, racing and the futility stop in the forge.
2. Cycle 5 on the three candidates; sealed puzzle run at the end.
3. Format R receipt with per-stage verdicts and times.

## 验收（预登记）

1. Stage 2 agrees with whole games on both sentinels (or is dropped as stated).
2. Each candidate has a verdict from the stage that stopped it, with time; the sealed puzzle result is reported once.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: both seats of each team use one model; eliminations by the rules core. Collisions and flags: candidate (2) concerns bombs; (3) concerns railway lines; flags revealed under rules v2. Caches: none across positions beyond the existing table.

## 门的盲区

- Stage 2 measures the value of the first differing move with a fixed continuation player; it can miss effects that need the candidate to play on (stage 3 covers those for survivors).

## 范围

`tests/forge`, `config/forge.json`, `docs/FORGE.md`, `tests/verify/fg2-funnel-cycle5.py`, `docs/TICKET_FG2.md`, `docs/REPORTS/fg2-funnel-cycle5.md`, `ops/tasks/fg2-funnel-cycle5.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`; outputs in `data/derived/forge/` CONTROLLER_PROVISIONED.

## 裁定（主控 2026-12-13）

Your stop is correct and the result is valuable: divergence-point continuations rejected the doubling sentinel (H0 at deal 57) while whole games accepted it (H1 at deal 25). Likely mechanism, to state in the receipt as a hypothesis: depth gains accumulate over many moves, and a continuation played by the 20k champion measures only the value of one deeper move. Stage 2 is dropped as pre-registered. Continue in this same ticket (no new ticket): 1) implement stage 0 (arithmetic ceiling), stage 1 (200-root change rate, node cost, and the 35 development puzzles), stage 3 (whole-game screen SEQUENTIAL elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=150 with the futility stop below -20 Elo after 20 deals), stage 4 (bundled cross-cycle 0/+20 confirmation) and racing across candidates; 2) validate stage 3 with futility on the two sentinels (same-player control must not accept; doubling must accept); 3) run cycle 5 on FGR0's three candidates (each first checked for false triggers on same-phase won games); 4) open the 30 sealed puzzles once at the end; 5) Format R receipt with the stage and time at which each candidate stopped. Each run within its stage cap; the cycle within 60 minutes of compute.

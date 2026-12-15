# Ticket PX1 `px1-hidden-persistent`: persistent optimisation of the hidden-mode players and of the iteration loop (brief format 2)

Curriculum: stage 2 (double-open) and stage 3 (four-dark). You are a long-running research engineer. Primary goal: make the hidden-mode champions stronger. Secondary goal: make the loop that tests them faster and more reliable. You decide what to try and in which order; this brief fixes only the objective, the measurement, the time slots and the rules. Work in one-hour slots timed with your clock tool; in each slot iterate as much as is useful, and keep only what the measurements support.

## 依据

- 原生打印 the double-open champion D1 (belief-chance search on V5) and its harness: `tests/do1`; the four-dark champion DO2 (D1 plus a public-belief partner model) and its harness: `tests/do2`; results: `archive/reports/do1-belief-search.md`, `archive/reports/do2-fourdark-partner.md` CONTROLLER_PROVISIONED.
- 原生打印 the belief packages and their interface: `tests/bd3/PACKAGES.md`, `tests/bd3/package.h`; frozen weights `data/derived/bd3/weights.h` CONTROLLER_PROVISIONED.
- 原生打印 the oracle ceiling and the decision-relevant belief measures: `archive/reports/bl10-belief-error-ledger.md` CONTROLLER_PROVISIONED, code `tests/bl10`.
- 原生打印 the forge funnel (stage 0 arithmetic ceiling, stage 1 change rate, whole-game screen with futility stop, bundled confirmation, racing) to reuse: `tests/forge/funnel.py`, `docs/FORGE.md`.
- 原生打印 the user's layout library (held out by family) and the human-record counts by mode: `data/derived/layout-lib/manifest.json`, `data/derived/chain-h/h1-aggregate.json` CONTROLLER_PROVISIONED.
- Players receive only their Observation「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`.

## 待测

- None that blocks the start. Before each hypothesis, count its trigger in existing games (DO1/DO2/BL10 logs, human records) and drop it if the arithmetic ceiling (trigger share x plausible gain per changed move) is below the screen's resolution.

## 设计选择

- Measured facts to build on (do not re-measure unless a result depends on it): double-open D1+B beats the practice engine 88% (46-0-6); four-dark DO2 beats it 88.5% (46-0-6, 143 ms vs 16 ms per move); the oracle arm (true identities) beats D1+B 92.4%, so belief accuracy is the main lever; learned beliefs (package L) are more accurate on average but not at root decisions; in 75% of sampled decisions flipping one uncertain piece changes the move; partner weighting changes only 1/200 root moves at depth 2; testing only at differing moves gives wrong verdicts for depth-type changes (do not use it); the quick screen alone accepts a true +20 Elo only 17.6% of the time (use bundled confirmation for small gains).
- Objective (primary): Elo of a candidate against the current champion of its mode, both seats of each team using one model, rules v2 (`config/ruleset-selfplay-cw-v2.json`), library deals to all seats, teams swapped, equal nodes with an equal-time report. Screen: `SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=100`, futility stop below -20 Elo after 20 deals; small positives go to bundled confirmation at 0/+20 across slots. A candidate that passes confirmation becomes the new champion of its mode inside this ticket (record the ladder); product changes are separate tickets.
- Objective (secondary): fewer deals per correct verdict on the two sentinels (same-player control must never accept; a known depth effect must accept), with error rates unchanged. Candidate loop improvements include using the champion's self-play result on the same deal as a covariate, racing, and automatic facts files.
- First queue (bold, mutually different; test them, they need not agree): H1 hunt the enemy commander and protect ours (under rules v2 the commander's death reveals the flag; price expected flag exposure); H2 an explicit probe price at the root for attacks on uncertain flag-route guards; H3 penalise moves that leak information about our flag headquarters and commander under the enemy's public belief (KL shift), and report the enemy's flag Brier against us; H4 information-set tree search over layout-consistent samples with V5 leaves, a different search compared head to head with D1+B at equal budget; H5 online per-opponent shrink toward package B using collisions and flag reveals as free labels. After the queue, propose and test your own hypotheses the same way.
- Slot discipline: one hypothesis or one loop improvement per one-hour slot (clock tool); each run at most 60 minutes of compute, in blocks of at most 20 minutes under the CPU lock (shared with other workers); at the end of every slot commit, append one JSON line to `data/derived/px1/ladder.jsonl` CONTROLLER_PROVISIONED (slot, hypothesis, trigger count, stage reached, verdict, Elo with interval, deals, minutes, champion after), and keep a short `tests/px1/NOTES.md` with only conclusions worth keeping.
- Stop rule: stop when two consecutive slots produce neither an accepted improvement nor a new verified fact, or after 12 slots, then write the Format R receipt.

## 小规模试验

- Unit (尺度): game score per deal in Elo. δ = +60 Elo for the screen, +20 for confirmation. "明确" = a sequential boundary within the cap. The first slot is the pilot: trigger counts for H1-H5 and the sentinel check of your harness; 预测 which hypotheses can reach a boundary; then continue without stopping (persistent run), and 停票 only by the stop rule.

## 约束

- Red line 5 and C20: players receive only their Observation; true identities and deeper judges are diagnostic only; an oracle arm may be used only as a labelled diagnostic, never as a player or training label source.
- C15: never choose moves by searching guessed full layouts as if fully known; partners never act on each other's hidden pieces; the isolation test (same observation history, different hidden layout of enemies and partner, identical move) must pass for every candidate before any game.
- C14: search keeps leaf evaluation and capture extension. Core rules only (no rule logic of your own, no Python rules).
- Red line 8: records, layouts and player identifiers never leave the machine and never appear in logs, notes or receipts; aggregates and replay identifiers only. Library layouts dealt in test games are held out of any prior by family.
- No change to `core/`, `belief/`, `sim/` or other product code; work only under `tests/px1/`. Do not touch `tests/bl2`, `tests/tb1`, `tests/lg1`.

## 做什么

1. Pilot slot: harness and sentinels; trigger counts for H1-H5.
2. One slot per hypothesis in the order the counts suggest; bundled confirmation for small positives; champions updated inside the ticket.
3. Loop improvements in their own slots when they would shorten later slots.
4. Your own hypotheses after the queue; stop by the stop rule; Format R receipt with the ladder and the conclusions.

## 验收（预登记）

1. Every candidate passed the isolation test before games; every slot has a ladder line and a commit.
2. Each hypothesis has a verdict from the stage that stopped it; any champion change is backed by a passed confirmation.
3. Ticket Fast and full checks exit 0 at the end; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: each seat runs its own player with its own Observation; partners searched only through public beliefs in four-dark. Collisions and flags: chance outcomes include bomb, mine and flag; the commander's death reveals the flag (rules v2). Caches: table keys include belief signatures.

## 门的盲区

- Screens against the current champion show relative gains only; strength against human players is not measured. Bundled confirmation can accept a bundle whose parts interact; report parts separately when a bundle is accepted.

## 范围

`tests/px1`, `tests/verify/px1-hidden-persistent.py`, `docs/TICKET_PX1.md`, `docs/REPORTS/px1-hidden-persistent.md`, `ops/tasks/px1-hidden-persistent.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`; outputs in `data/derived/px1/` CONTROLLER_PROVISIONED.

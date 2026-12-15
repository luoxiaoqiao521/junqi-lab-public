# Ticket DO1 `do1-belief-search`: a belief-chance search for double-open, probed in play against the gatekeeper (brief format 2)

Curriculum: stage 2 (double-open: each player sees its own and its partner's pieces; enemy pieces are hidden). The belief GO gate failed twice on flag location and high-confidence calibration, and that failure stays on record. Following a second opinion (Gemini), the open question is now tested directly in play, with two belief arms: model B (layout prior + joint consistency) isolates the value of the search itself, and package L (learned beliefs, recalibrated and shrunk toward B by a parallel ticket, BD3) comes second. Pre-committed kill rule: if D1 with package B does not beat the gatekeeper, the search design itself is rethought before any belief is blamed.

## 依据

- Double-open is an existing observation mode「enum class IdentityVisibility { OwnAndPublic, AllyAndPublic, AllIdentities };」：`observe/filter.h:5`, selected by the simulator's dual command「if (command=="simulate-dual") visibility=jq::IdentityVisibility::AllyAndPublic;」：`sim/main.cpp:478`.
- Model B is built from the Observation only「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`.
- 原生打印 the champion search and evaluation to reuse as the leaf engine (product V5): `sim/v5_search.h`.
- 原生打印 the design notes and second-opinion inputs this ticket implements: `docs/decisions.md` (entries of 2026-12-13 on D1, BD1 and BD2).

## 待测

- Cost per move and depth reached at a fixed node budget in double-open positions (step 0, 200 positions from library deals); if a move exceeds 2 seconds at the budget needed for depth 2, stop and report.
- The gatekeeper's average time per move in double-open (the practice engine, v3 with the proof hook), so the receipt reports both sides' time.

## 设计选择

- Search (D1): our team's pieces are known (own and partner). Each enemy piece carries a rank distribution from the belief package. A collision with an uncertain piece is a chance node over outcome classes (attacker wins, defender wins, both removed, mine, bomb, flag); beliefs are conditioned inside that branch only. Enemy moves are weighted by a policy built from what the enemy can know: the public belief about our pieces plus a shallow tactical score, never our true identities. Leaves use V5's evaluation in expectation (material linear in rank probabilities; flag pressure weighted by flag-headquarters probabilities; commander exposure). The position table key includes a belief signature.
- Belief interface: `BeliefPackage::predict(...)` as specified in BD3 (`tests/bd3/PACKAGES.md` once delivered). This ticket starts with package B (wrapping `seat_posterior`) and adds package L when BD3 delivers it.
- Match: double-open, rules v2 (`config/ruleset-selfplay-cw-v2.json`), library deals dealt to all four seats, teams swapped, both seats of a team played by the candidate; opponent = the practice engine (v3 with the proof hook) in double-open.
- Sequential test, one sample per deal (two games, teams swapped), applied separately to each arm: `SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=200`.
- Budgets: fixed node budget per arm, same for both arms; time per move reported for both sides; an equal-node comparison D1+B versus D1+L is reported after both screens.

## 小规模试验

- Unit (尺度): game score per deal, expressed in Elo. δ = +60 Elo (the screen's alternative). "明确" = the sequential test reaches its accept or reject boundary within the cap; otherwise "undecided". Pilot: the feasibility probe of step 0 plus 20 deals of D1+B; 预测 the number of deals the screen will need; 停票 and report after the pilot before running the full screens.

## 约束

- Red line 5 and C20: the player receives only its double-open Observation; the isolation test (same observation history, different hidden enemy layout, identical move) must pass before any game.
- C15: no move is chosen by solving guessed full layouts as if fully visible; hidden information enters only through chance nodes and the enemy-knowledge policy; the enemy never sees our true pieces in the model.
- C14: the search has a leaf evaluation and capture extension.
- Library layouts dealt in test games are excluded from any prior used by the packages (held out by family). Red line 8: layouts and records stay local; aggregates only.
- No change to `core/`, `belief/` or product players; the player lives under `tests/do1/` until a product ticket.
- Do not touch BD3's files (`tests/bd3`) or the forge (`tests/forge`).

## 做什么

0. Feasibility probe (cost, depth) and the gatekeeper's time per move; isolation test; report conflicts once.
1. D1 with package B; pilot of 20 deals; stop and report.
2. After the controller's go: full screen of D1+B; then D1+L once BD3 delivers; equal-node D1+B versus D1+L.

## 验收（预登记）

1. The isolation test passes; determinism (same seed and budget give the same moves).
2. Each arm has a sequential verdict (accept, reject or undecided within the cap) with time per move reported for both sides.
3. Kill rule applied as pre-committed.
4. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: our two seats are searched with known pieces; the two enemy seats through beliefs; eliminations handled by the rules core. Collisions and flags: chance outcomes include bomb, mine and flag; flag reveal under rules v2 makes the flag head certain. Caches: the position table includes a belief signature so different information states never share entries.

## 门的盲区

- The screen catches whether D1 beats the gatekeeper by a large margin; it cannot detect small gains below about +30 Elo, and it does not cover four-dark (partners hidden from each other), which needs a separate partner model.

## 范围

`tests/do1`, `tests/verify/do1-belief-search.py`, `docs/TICKET_DO1.md`, `docs/REPORTS/do1-belief-search.md`, `ops/tasks/do1-belief-search.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`, blocks of at most 20 minutes.

## 裁定（主控 2026-12-13）

Pilot accepted: D1+B 34-0-6 over 20 deals against the practice engine in double-open, LLR 2.121; the kill rule is not triggered.
1. B arm full screen: continue the SAME pre-registered sequential test (SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=200), keeping the 20 pilot deals as its prefix (the test was pre-registered from deal 1 and allows continuous monitoring; same deal sequence, same budget). Stop at the first boundary.
2. L arm: BD3 delivered. The frozen shrunk package L weights are copied into your worktree at data/derived/bd3/weights.h (SHA-256 prefix f15b14626fe08d06) with the interface notes at data/derived/bd3/PACKAGES.md; the source is on branch codex/bd3-belief-package (tests/bd3/package.h, model.h), being merged into main now. Wire L through the same interface, record its fingerprint, keep the held-out-by-family prior rule, run the isolation test, then the same sequential screen on a fresh deal range. <span data-source="CONTROLLER_PROVISIONED"></span>
3. Then the equal-node comparison D1+B versus D1+L (S stage 0/+60, cap 150 deals), and report time per move for every arm.
4. Each run within 60 minutes of compute; Format R receipt; commit; stop.

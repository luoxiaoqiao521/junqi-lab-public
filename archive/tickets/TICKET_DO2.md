# Ticket DO2 `do2-fourdark-partner`: extend the double-open belief search to four-dark with a partner model built from public information only (brief format 2)

Curriculum: stage 3 (four-dark: each player sees only its own pieces; partners cannot see each other's). D1 (double-open, `tests/do1`) beats the practice engine about 88% with layout-prior beliefs (package B). In four-dark D1 cannot search the partner as a known teammate: that would either read hidden truth (red line 5) or give partners shared hidden knowledge (C15). This ticket adds the missing piece: partner turns become chance nodes whose move weights come from a policy computed on a public belief (what anyone could infer from public history), never on my private pieces. In double-open the same code reduces to D1's current team search.

## 依据

- Four-dark observation mode「enum class IdentityVisibility { OwnAndPublic, AllyAndPublic, AllIdentities };」：`observe/filter.h:5`.
- 原生打印 the double-open search, its match harness and the belief-package interface: `tests/do1`, `tests/bd3/PACKAGES.md`, `tests/bd3/package.h`.
- 原生打印 the D1 and BL10 receipts (double-open results; oracle ceiling 92.4%): `archive/reports/do1-belief-search.md`, `archive/reports/bl10-belief-error-ledger.md` CONTROLLER_PROVISIONED.
- The model-B posterior from the Observation only「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`.

## 待测

- Cost per move and depth of the four-dark search at D1's node budget (step 0, 200 four-dark positions from library deals); stop if a move exceeds 2 seconds at the budget needed for depth 2.
- Trigger rate: how often the partner's next move resolves a threat to or by our team within two moves, counted in 300 practice-engine four-dark games and the human four-dark records before coding the policy; report it.

## 设计选择

- Two beliefs per player: `mine` (own Observation and public history) and `public` (public history only, blind to my own pieces). Partner turns: chance node over the partner's legal-by-belief moves weighted by a softmax of a shallow V5 score under `public`; partner collisions are chance nodes as in D1. Enemy turns: as D1 (weighted by what the enemy can know, i.e. the public belief about our pieces). Leaves: V5 evaluation in expectation under `mine`. The position table key includes both belief signatures.
- Each seat of a team runs its own copy of the player with its own Observation (no shared state between partners).
- Match: four-dark, rules v2 (`config/ruleset-selfplay-cw-v2.json`), library deals to all four seats, teams swapped; opponent = the practice engine (v3 with the proof hook) in four-dark; package B for beliefs. `SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=150`.
- Ablation at equal nodes: partner as public-belief chance node versus partner moves weighted uniformly over belief-legal moves (`SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=100`).

## 小规模试验

- Unit (尺度): game score per deal in Elo. δ = +60 Elo. "明确" = a boundary within the cap. Pilot: the step-0 probe plus 20 deals against the practice engine; 预测 the deals needed; 停票 and report after the pilot before the full screen.

## 约束

- Red line 5 and C20: each player receives only its four-dark Observation; the isolation test must swap the hidden layout of the enemies **and of the partner** and still give identical moves.
- C15: no guessed full layout is searched as if known; partners never act on each other's hidden pieces; the partner policy reads only the public belief.
- C14: leaf evaluation and capture extension retained.
- Library layouts dealt in test games are excluded from any prior (held out by family); red line 8.
- No change to `core/`, `belief/` or products; code under `tests/do2/`. Do not touch `tests/bl2` or `tests/tb1`.

## 做什么

0. Cost probe, trigger count, isolation test; report once.
1. Partner model and the four-dark harness; pilot of 20 deals; stop and report.
2. After the controller's go: full screen; ablation.

## 验收（预登记）

1. Isolation (including the partner's hidden pieces) and determinism pass.
2. The screen and the ablation each reach a boundary or report undecided at the cap, with time per move for both sides.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: my seat searched with my pieces known; the partner and both enemies through beliefs; eliminations by the rules core. Collisions and flags: chance outcomes include bomb, mine and flag; the commander's death reveals the flag (rules v2), which makes that flag head certain. Caches: the table key includes both belief signatures.

## 门的盲区

- The screen against the practice engine shows a large margin or not; it cannot measure strength against a strong four-dark opponent (the ladder moves to player-versus-player once a four-dark champion exists).

## 范围

`tests/do2`, `tests/verify/do2-fourdark-partner.py`, `docs/TICKET_DO2.md`, `docs/REPORTS/do2-fourdark-partner.md`, `ops/tasks/do2-fourdark-partner.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`, blocks of at most 20 minutes.

## 裁定（主控 2026-12-13）

Pilot accepted: 35-0-5 against the practice engine in four-dark, LLR +2.294, 145.51 ms per move, isolation 16/16.
1. Full screen: continue the same pre-registered sequential test (SEQUENTIAL elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=150), keeping the 20 pilot deals as its prefix (pre-registered from deal 1, continuous monitoring allowed; same deal sequence and budget). Stop at the first boundary.
2. Ablation (public-belief partner weighting versus equal weighting): skipped by the funnel's stage-1 rule, because it changes the move on only 1 of 200 roots, so no game test can show a difference at this depth. Record it as: partner weighting rarely changes root moves at depth 2; its value is untested at greater depth.
3. Report time per move for both sides and the non-wins with replay identifiers (deal, team, ply) so LG1-style analysis can follow.
Format R receipt; commit; stop.

# Ticket BL2 `bl2-decision-beliefs`: make beliefs accurate where decisions are made (brief format 2)

Curriculum: stage 2 (double-open), then stage 3. BL10 measured the oracle ceiling: D1 with true enemy identities beats D1 with layout-prior beliefs (package B) at 92.4%, so belief accuracy is the main bottleneck in the hidden modes. The learned package L is more accurate on average (engine-game three-head loss -2.69%) but not at root decisions (paired root value: engine +0.272 [-0.140, +1.025], human -0.180 [-0.314, -0.053]). This ticket targets decision-relevant accuracy: errors weighted by how much they change the root move, with BL10's concrete lead first (engineer odds in plies 31-80 where hard rules already exclude identities).

## 依据

- 原生打印 BL10's ledger, root-sensitivity measure and oracle result: `archive/reports/bl10-belief-error-ledger.md` CONTROLLER_PROVISIONED, code `tests/bl10`.
- 原生打印 the belief packages and learned-model code: `tests/bd3/PACKAGES.md`, `tests/bd3/package.h`, `tests/bd2/fit.py`, `tests/bd2/features.h`; frozen weights `data/derived/bd3/weights.h` CONTROLLER_PROVISIONED.
- 原生打印 the D1 double-open harness for the play check: `tests/do1`.
- The model-B posterior from the Observation only「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`.

## 待测

- Engine-game training data available: count DO1 and BL10 engine games with replayable predictions; if fewer than 300 double-open engine games exist, generate more D1-versus-practice-engine games on a training deal range (never the test range) and report the count.
- The share of root decisions whose move changes when one uncertain piece's identity is flipped (BL10 measure), by phase; this sets the weighting.

## 设计选择

- Objective: sensitivity-weighted belief loss — each piece's log-loss weighted by how much flipping its identity changes the root move's value (BL10). Reported alongside plain log-loss and calibration.
- Changes, tested one at a time offline (seconds per evaluation): (1) engineer-odds calibration in plies 31-80 given hard exclusions; (2) training the residual heads on human plus engine games with an opponent-type feature, sample-weighted by root sensitivity; (3) shrink factor toward B learned per opponent type. Keep a change only if the sensitivity-weighted loss improves with an interval excluding zero on held-out games (split by game and layout family).
- Play check for the best offline variant: D1 + new package versus D1 + B, double-open, rules v2, library deals, teams swapped, equal nodes, `SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=150`; plus the paired root-value comparison on held-out positions.

## 小规模试验

- Unit (尺度): sensitivity-weighted loss in nats per prediction (offline); game score per deal in Elo (play). δ = 10% relative improvement offline; +60 Elo in play. "明确" = the interval excludes zero for the offline improvement; a sequential boundary within the cap in play. Pilot: change (1) offline only; 预测 the offline interval width for (2) and (3); 停票 and report after the pilot if a 明确 answer is impossible.

## 约束

- Red line 5 and C20: truth labels only for training and scoring; prediction from the replaying seat's Observation and public history; isolation test on every new package.
- C15: no search change; D1's design unchanged in the play check.
- Red line 8: records, layouts and player identifiers stay local; aggregates only; outputs in `data/derived/bl2/` CONTROLLER_PROVISIONED.
- Red line 4: libraries only in `build/venv-train`.
- No change to `belief/`, `core/` or products; code under `tests/bl2/`. Do not touch `tests/do2` or `tests/tb1`.

## 做什么

0. Data counts and sensitivity shares; report once.
1. Pilot: change (1) offline; stop and report.
2. After the controller's go: changes (2) and (3) offline; the best variant frozen as a package with isolation and determinism tests; play check.

## 验收（预登记）

1. Every package used passes isolation and determinism tests.
2. Each change has an offline verdict with interval; the play check reaches a boundary or reports undecided.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: predictions per enemy seat; in double-open the partner is visible. Collisions and flags: outcome classes include bomb, mine and flag; flag reveal under rules v2 resolves the flag head. Caches: none.

## 门的盲区

- Offline sensitivity weighting uses D1's current search; a better search could weight errors differently. The play check covers double-open only.

## 范围

`tests/bl2`, `tests/verify/bl2-decision-beliefs.py`, `docs/TICKET_BL2.md`, `docs/REPORTS/bl2-decision-beliefs.md`, `ops/tasks/bl2-decision-beliefs.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`, blocks of at most 20 minutes.

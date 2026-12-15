# Ticket BD3 `bd3-belief-package`: fix high-confidence calibration and freeze two belief packages for the D1 search probe (brief format 2)

Curriculum: stage 2 (double-open) entry work, then stage 3. BD2 (learned residual beliefs) fixed collision calibration (ECE 0.005) and improved log-loss by 15.2% over rules-only and 9.4% over the layout-prior model B. The pre-registered GO gate still FAILED on flag location (Brier 0.232; a coin flip is 0.25) and high-confidence bomb identity (ECE 0.089; underconfident in double-open, predicted 77% vs actual 94%). On 300 practice-engine games the learned model was 3.0% worse than B; the best shrink toward B was alpha = 0.56. The gate stays recorded as failed. Following a second opinion (Gemini), the next question is tested in play: a parallel ticket (D1) builds the belief-chance search, and this ticket supplies its belief inputs. It fixes the confident-identity calibration, diagnoses flag inference by phase without chasing the 0.20 threshold, and freezes two belief packages behind one interface.

## 依据

- 原生打印 the BD2 receipt (gates, transfer, alpha, per-group ECE): `archive/reports/bd2-learned-belief.md` CONTROLLER_PROVISIONED.
- 原生打印 the BD2 method, features and training code to extend: `tests/bd2/METHOD.md`, `tests/bd2/fit.py`, `tests/bd2/features.h`, `tests/bd2/projection.h`.
- The model-B posterior is built from the Observation only「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`.

## 待测

- Whether a separate development fold exists that was used neither for BD2 training, its temperature fold, nor its sealed test fold; if not, carve one from BD2's training games (reducing training) and say so. The BD2 test seal must not be reopened for fitting.
- Size of the double-open high-confidence bomb group in the development fold (BD2's test had 100); if under 50, pool by confidence group across modes with a mode indicator and report.

## 设计选择

- Calibration fix: per group (mode × head × confidence band) temperature or isotonic mapping fitted on the development fold only; choose the simpler one unless isotonic lowers development ECE by more than 0.005.
- Flag diagnostic only: flag Brier by phase (plies 0-30, 31-80, 81+) and by events next to each headquarters; no new gate.
- Two frozen packages behind one interface (`BeliefPackage::predict(const Observation&, public history) -> per-piece rank distribution, collision-outcome distribution, flag-headquarters distribution`):
  - package B: the existing layout-prior model with joint consistency (no learning);
  - package L: the BD2 learned model plus this ticket's calibration, shrunk toward B by alpha fitted on the 300 practice-engine transfer games only (never on games used later to judge D1).
- Both packages: isolation test (same observation history, different hidden layout, identical outputs); deterministic; C++ inference for package L (export the trees to C++ arrays; no Python at play time).
- Evaluation once on BD2's sealed test fold (reported as the seal's second use) and on the transfer games: high-confidence bomb ECE target < 0.01 (reported, not a block for D1's B arm).

## 小规模试验

- Not a strength gate. Unit (尺度): ECE and log-loss in nats per prediction. δ = 0.01 ECE. "明确" = the bootstrap interval clustered by game lies entirely below 0.01 or entirely above it. Pilot: fit on half the development fold and evaluate on the other half; 预测 the final interval width; 停票 and report after the pilot if a 明确 answer is impossible.

## 约束

- Red line 5 and C20: training labels are true identities; prediction uses only the replaying seat's Observation and public history.
- C15: no search here.
- Red line 8: records, layouts and player identifiers stay local; aggregates only; outputs in `data/derived/bd3/` CONTROLLER_PROVISIONED.
- No change to `belief/`, `core/`, players or rules; the packages live under `tests/bd3/` until a product ticket.
- Do not touch the D1 ticket's files (`tests/d1`) or the forge (`tests/forge`).

## 做什么

0. Folds and group sizes (待测); report conflicts once.
1. Calibration fix and flag diagnostic.
2. Package interface, package B and package L (C++ inference), isolation tests, determinism.
3. Evaluation; write `tests/bd3/PACKAGES.md` describing both packages and their hashes for the D1 ticket.

## 验收（预登记）

1. Both packages pass the isolation and determinism tests; C++ and Python predictions for package L agree within 1e-6.
2. Calibration results and the flag diagnostic are reported with intervals; alpha and its fitting data are recorded.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: packages predict for enemy seats and (four-dark) the partner separately. Collisions and flags: outcome classes include bomb, mine and flag; flag reveal under rules v2 makes the flag head certain. Caches: none.

## 门的盲区

- Calibration catches over- and under-confidence; it cannot show the search benefits (the D1 ticket measures play).

## 范围

`tests/bd3`, `tests/verify/bd3-belief-package.py`, `docs/TICKET_BD3.md`, `docs/REPORTS/bd3-belief-package.md`, `ops/tasks/bd3-belief-package.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`.

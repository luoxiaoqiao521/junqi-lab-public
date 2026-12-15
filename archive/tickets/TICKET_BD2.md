# Ticket BD2 `bd2-learned-belief`: a learned belief model that treats every attack as a choice (trained on human records, measured with BD1's harness; brief format 2)

Curriculum: entry work for stage 2 (double-open) and stage 3 (four-dark). BD1 (archived `0dcc21c`) found the current beliefs NO-GO on every pre-registered threshold. The layout prior helps (log-loss down about 5-7% versus rules-only counting), but the behaviour likelihood makes beliefs overconfident: when it says "the attacker loses" with P > 0.7 it averages 84.8% while the attacker actually loses 45.8%. The likely cause is selection. A collision happens because a player chose to attack while knowing its own piece, and the observer ignores that evidence. Flag-headquarters Brier (0.244) is close to the 0.25 of a 50/50 guess. Identity beliefs at high confidence are already well calibrated (P(bomb) > 0.7 ECE 0.0035). A second opinion (Gemini, scrubbed packet) agreed with the selection diagnosis and suggested the model class and safeguards adopted below. Its suggestions are inferences, not measurements.

## 依据

- 原生打印 the BD1 receipt with all tables, the high-risk group and the retrospective: `archive/reports/bd1-belief-calibration.md`.
- 原生打印 the BD1 measurement harness to reuse (per-seat replay from the Observation, scoring, isolation test, bootstrap by game): `tests/bd1/METHOD.md`, `tests/bd1/replay.cpp`, `tests/bd1/statistics_bd1.py`.
- 原生打印 BD1 outputs (per-stratum tables, fingerprints): `data/derived/bd1/full.json`. CONTROLLER_PROVISIONED
- The current per-seat posterior is built from the Observation only「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`.
- 原生打印 the isolated training environment already used by earlier waves: `build/venv-train`.

## 待测

- Whether gradient-boosted tree libraries (LightGBM or CatBoost) are available in `build/venv-train`; if not, install one into that venv only, recording version, source and SHA-256 (red line 4). If installation is not possible, fall back to regularised logistic regression and say so.
- Whether player identities can be grouped for held-out splits: hash any player identifier locally to an opaque group id (never printed or stored in plain form); if the records carry no usable identifier, split by game and layout family only and state it.
- Cost of training plus scoring; the whole run must fit in 60 minutes of compute; otherwise reduce features and report.

## 设计选择

- Three learned heads, each a residual correction on top of BD1's model B (layout prior + joint consistency; B's log-probabilities are the base margin):
  1. collision outcome given that this attack was chosen (attacker wins / defender wins / both removed / mine / bomb / flag);
  2. each hidden piece's rank;
  3. which headquarters holds each unrevealed flag.
- Features are computed strictly online from one seat's Observation and public history: starting slot, moves made and when, never-moved duration, railway turns, camp use, approaches to and retreats from pieces of known or bounded rank, collision history, guarding and blocking near each headquarters, whether the other headquarters' piece ever moved, mode flag (four-dark or double-open), game phase, quiet-move counter.
- Model class: gradient-boosted trees with B as the base margin; game-weighted so long games do not dominate.
- Joint consistency: after the per-piece head, zero out rule-impossible ranks and project onto each seat's remaining stock (iterative proportional fitting); report also importance-sampled valid assignments for the flag and commander heads if that changes Brier by more than 0.005.
- Held-out discipline: group by game, by hashed player id where available, and by layout family; a separate calibration fold for a single temperature per head; the test fold is touched once.
- Pre-registered GO thresholds (BD1's, unchanged): collision-outcome ECE < 0.04 after the temperature; overall log-loss at least 15% better than A; flag-headquarters Brier < 0.20 before the commander's death. Additional: the learned model must beat B by at least 3% log-loss; the high-confidence identity groups must stay calibrated (ECE < 0.01).
- Transfer check, report only: generate 300 four-dark games of the practice engine (v3 with the proof hook) on library deals, rules v2, and score the same heads there; report log-loss versus B and ECE, and the shrink factor α in [0, 1] toward B that minimises engine-game log-loss.

## 小规模试验

- Not a strength gate. Unit (尺度): nats per prediction, Brier, ECE. δ = 15% relative log-loss improvement over A. "明确" = the 95% interval (bootstrap clustered by game) excludes the threshold, or lies entirely within ±δ/2 of it. Pilot: train on 30% of training games and evaluate on 100 held-out games per mode; 预测 the full-run interval width; 停票 and report after the pilot if the full run cannot give a 明确 answer.

## 约束

- Red line 5 and C20: truth labels are used only for training and scoring; prediction uses only the replaying seat's Observation and public history; the isolation test of BD1 (same observation history, different hidden layout, identical predictions) must pass for the learned model.
- C15: no search and no move choice in this ticket.
- C02: no global SPSA; this is supervised fitting with held-out validation.
- Red line 8: human records, layouts and player identifiers never leave the machine and never appear in logs, receipts or model context; only aggregates; outputs in `data/derived/bd2/`; model files stay local. CONTROLLER_PROVISIONED
- Red line 4: any new library lives only in `build/venv-train`, with version, source and SHA-256 recorded.
- No change to `belief/`, `core/`, players, rules or observation configs.
- Do not touch files of parallel work (`tests/forge`, `config/forge.json`).

## 做什么

0. Check libraries, identifiers and cost (待测); report conflicts once.
1. Online feature extraction in C++ under `tests/bd2/` reusing BD1's replay; export feature rows with labels for training (local files only).
2. Training and calibration in `build/venv-train`; scoring with BD1's harness; isolation test on the learned model.
3. Pilot, then the full run; GO or NO-GO per threshold with intervals, by mode and phase, with BD1's A/B/C alongside.
4. Transfer check on 300 practice-engine four-dark games (report only).

## 验收（预登记）

1. The isolation test passes for every head.
2. Every pre-registered threshold is evaluated with intervals and a GO/NO-GO verdict; the transfer check is reported.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: predictions per enemy seat and (four-dark) the partner, reported separately. Collisions and flags: outcome classes include bomb, mine and flag; flag reveals under rules v2 are scored events. Caches: none.

## 门的盲区

- Calibration on held-out human games catches overconfidence and missing signal; it cannot show that a search over these beliefs plays well (next ticket), and human-trained features may not transfer to engine opponents (the transfer check is the early warning).

## 范围

`tests/bd2`, `tests/verify/bd2-learned-belief.py`, `docs/TICKET_BD2.md`, `docs/REPORTS/bd2-learned-belief.md`, `ops/tasks/bd2-learned-belief.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`, blocks of at most 20 minutes; outputs in `data/derived/bd2/`. CONTROLLER_PROVISIONED

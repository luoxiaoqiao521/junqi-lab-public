# Ticket BD1 `bd1-belief-calibration`: how well do our beliefs about hidden pieces predict reality? (calibration on human records, no new games; brief format 2)

Curriculum: entry work for stage 2 (double-open) and stage 3 (four-dark). Before building any hidden-information search (the planned belief-chance search "D1", or an information-set tree search alternative), we must know whether the existing belief components predict hidden identities well enough to search over. This ticket measures that on held-out human games, from one seat's observation stream only, with pre-registered go/no-go thresholds. No player changes, no new games. A second opinion (Gemini, scrubbed packet) proposed the metrics and the ablation ladder; its thresholds are engineering estimates and are labelled provisional here.

## 依据

- The per-seat posterior is built from the Observation only「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`, optionally with behaviour evidence「const BehaviourEvidence* behaviour=nullptr) {」：`belief/seat_posterior.h:238`.
- Behaviour evidence bundles move history and a learned likelihood「struct BehaviourEvidence {」：`belief/behaviour.h:46`.
- The layout prior is a per-node rank distribution「std::array<RankProbabilities,kNodes> weights_{};」：`belief/opening_prior.h:10`.
- The human-record intake selects four-dark expert games by mode「if source.expert and source.mode == {"dark"}:」：`tools/chain_h_intake.py:47`.
- 原生打印 record counts by mode (four-dark 1,403; double-open 226; unknown 2,241 games, plus the external package): `data/derived/chain-h/h1-aggregate.json`; external package copy `build/ext/teaonly`.
- 原生打印 the human layout prior with its cross-validation folds: `data/derived/c3-human-layout-prior/calibration.json`.
- 原生打印 the user's layout library (alternative prior source): `data/derived/layout-lib/manifest.json`.

## 待测

- Which records carry enough history to replay from one seat's observation (full move list and collision outcomes): step 0 counts per mode and source; if fewer than 300 four-dark games qualify, stop and report.
- Overlap between library layouts and the layouts in evaluation games (identical 25-slot layouts): step 0 counts; overlapping layouts are excluded from the library prior for those games.
- Cost: seconds per replayed game with all ablations; if the full run exceeds 60 minutes, sample games uniformly and report the sample size.

## 设计选择

- Replay each qualifying game once per seat, using only that seat's Observation and public events (red line 5); hidden identities from the record are used only to score predictions afterwards.
- Predictions scored, at every collision involving an enemy piece (before the outcome is applied) and at every flag reveal:
  - collision outcome class (attacker wins / defender wins / both removed / mine / bomb / flag);
  - the enemy piece's rank (12 classes);
  - which headquarters holds the flag, for each enemy seat whose flag is not yet revealed.
- Metrics: multi-class log-loss, Brier score, and expected calibration error (ECE) with high-stakes bins reported separately (P(bomb), P(flag), P(lose) > 0.7).
- Ablation ladder (each adds one component): A hard rules and stock counting only; B + layout prior (human prior and library prior reported separately) + joint consistency (current posterior); C + behaviour likelihood. Reported by game phase (plies 0-30, 31-80, 81+) and by mode (four-dark, double-open).
- Held-out discipline: the human layout prior is evaluated only on games from its held-out folds; library-prior evaluation excludes identical layouts.
- Provisional go/no-go thresholds (second-opinion estimates, pre-registered here; the controller may revise them only before seeing results): GO for building a hidden-information search if (1) collision-outcome ECE < 0.04 after at most a single temperature scaling fitted on a separate fold, (2) C improves log-loss over A by at least 15% overall, and (3) flag-headquarters Brier < 0.20 before the commander's death. Behaviour likelihood enters the inner search only if it adds at least 3% log-loss over B after ply 15.

## 小规模试验

- Not a strength gate. Unit (尺度) of the quantity compared: log-loss in nats per prediction, Brier, ECE. δ = 15% relative log-loss improvement of C over A. "明确" = the bootstrap 95% interval over games (clustered by game) excludes 0 for the improvement, or lies entirely within ±δ/2. Pilot: 100 games per mode first; 预测 the full-run interval width from the pilot variance; 停票 and report after the pilot if the predicted full-run width cannot give a 明确 answer.

## 约束

- Red line 5: predictions use only the replaying seat's Observation and public history; truth is used for scoring after the fact only (a separate hindsight column, C20).
- C15: this ticket builds no search; nothing chooses moves.
- C20: the scores are calibration statistics, not per-move error labels.
- Red line 8: human records and layouts never leave the machine and never appear in logs, receipts or model context; only aggregates. Outputs go to `data/derived/bd1/`.
- No change to `belief/`, `core/`, players, rules or observation configs; read-only use.
- Do not touch files of parallel tickets (`tests/forge`, `tools/ticket_lint.py`, `tools/worktree_assets.py`, `start-mvp.ps1`, `sim/ladder.h`).

## 做什么

0. Count qualifying games per mode and source; library-layout overlap; per-game cost. Report conflicts once.
1. Native replay-and-score tool in `tests/bd1/` (C++, core rules and existing belief code only).
2. Pilot (100 games per mode), then the full run if the pilot can give a clear answer.
3. Report tables by ablation, phase, mode and prior source; state GO or NO-GO per threshold.

## 验收（预登记）

1. Every prediction is made before its outcome is applied, from one seat's observation (verified by an isolation test: same observation history with a different hidden layout gives identical predictions).
2. The three thresholds are evaluated and reported with intervals; GO/NO-GO stated per threshold.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: predictions for each enemy seat and (four-dark) the partner's pieces are scored separately. Collisions, flags: outcome classes include bomb, mine, flag; flag reveal under rules v2 is a scored event. Caches: none.

## 门的盲区

- Calibration catches beliefs that are wrong or overconfident; it cannot show that a search over them will play well (that is the next ticket).
- Human-game calibration may not transfer to games against our own engines (behaviour differs); the next ticket re-checks calibration in engine games.

## 范围

`tests/bd1`, `tests/verify/bd1-belief-calibration.py`, `docs/TICKET_BD1.md`, `docs/REPORTS/bd1-belief-calibration.md`, `ops/tasks/bd1-belief-calibration.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`, blocks of at most 20 minutes; outputs in `data/derived/bd1/`.

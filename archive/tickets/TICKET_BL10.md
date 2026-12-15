# Ticket BL10 `bl10-belief-error-ledger`: why belief predictions differ from the post-game truth, and whether belief accuracy matters in play (brief format 2)

Curriculum: stage 2 (double-open), then stage 3. Learned beliefs (package L) predict better on average than the layout-prior beliefs (package B; log-loss -9.4%), yet in play D1+L and D1+B were indistinguishable (150 deals, undecided). The user wants a closed loop that explains where predictions differ from the post-game review and improves accuracy efficiently, confirmed cheaply before heavier investment. A second opinion (Gemini) warned that "value lost under hindsight truth" measures the value of perfect information, not avoidable error, and proposed an oracle-ceiling test; both corrections are adopted. Every item ends in a table or a measured number.

## 依据

- 原生打印 the D1 search, both belief packages and their interface: `tests/do1`, `tests/bd3/PACKAGES.md`, `tests/bd3/package.h`; the frozen package L weights `data/derived/bd3/weights.h` CONTROLLER_PROVISIONED.
- 原生打印 the BD1, BD2, BD3 and DO1 receipts: `archive/reports/bd1-belief-calibration.md`, `archive/reports/bd2-learned-belief.md`, `archive/reports/bd3-belief-package.md`, `archive/reports/do1-belief-search.md` CONTROLLER_PROVISIONED.
- The model-B posterior is built from the Observation only「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`.

## 待测

- Whether DO1's games logged per-move predictions; if not, replay them (deterministic) to regenerate predictions; report the count of engine-game predictions available.
- Cost of root-sensitivity computation per decision (step 0, 100 decisions); if the full set exceeds 20 minutes, sample and report.

## 设计选择

- B0, oracle ceiling (the decisive question first): D1 with an oracle belief (one-hot true identities of enemy pieces) versus the practice engine and versus D1+B, double-open, rules v2, library deals, teams swapped, same node budget; `SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=100`. The oracle arm is a diagnostic only (never a player, never promoted, reported in a separate hindsight column under C20). Reading: if D1+oracle barely beats D1+B, belief accuracy is not the bottleneck and search or sampling is; if it beats it by a lot, belief accuracy is worth pursuing.
- B1, error ledger: for held-out human games and DO1 engine games, every prediction versus post-game truth, by phase and by piece class, emphasising game-critical pieces (flag, bomb, commander, engineer, mine) rather than flat log-loss; cause tags computed by rule, not by hand: wrong prior (prior already far from truth before any evidence), evidence available but not moving the belief (a move or collision that should have changed it under the hard rules), selection (attack-chosen collisions), opponent type (human versus engine).
- B2, decision relevance without perfect-information bias: (a) root-action sensitivity — for each decision, how much flipping one uncertain piece's identity changes the root move's value; weight each piece's belief error by that sensitivity; (b) pairwise comparison of packages B and L on the same positions: value of L's root move minus value of B's root move, evaluated with the true position (difference of two belief versions, which removes the clairvoyance bias).
- B3 only if B0 shows belief accuracy matters: name the largest sensitivity-weighted error cluster and propose one fix; no training in this ticket.

## 小规模试验

- Unit (尺度): game score per deal in Elo for B0; nats per prediction and sensitivity-weighted error for B1 and B2. δ = +60 Elo for B0 (screen alternative). "明确" = B0's sequential test reaches a boundary within its cap. Pilot: 20 deals of the oracle arm; 预测 the deals needed; 停票 after the pilot only if B0 cannot reach a boundary within its cap.

## 约束

- Red line 5 and C20: the oracle arm reads the truth by design and is labelled diagnostic-only; no player, package or training label is derived from it; all hindsight measures are diagnostic columns.
- C15: D1 arms other than the oracle keep the existing no-fusion design.
- Red line 8: records, layouts and player identifiers stay local; aggregates and replay identifiers only.
- Each run at most 60 minutes of compute; no product, core or belief-module change; do not touch `tests/fgr0`.

## 做什么

0. Prediction availability and costs; report conflicts once.
1. B0 oracle ceiling (pilot, then the screen).
2. B1 ledger and B2 decision-relevance measures.
3. `docs/REPORTS/bl10-belief-error-ledger.md`: the ceiling verdict, the ledger tables, the sensitivity-weighted ranking, and (if warranted) the one proposed fix with its target cluster and frequency.

## 验收（预登记）

1. B0 reaches a boundary or reports undecided at the cap, with time per move; the oracle arm is labelled diagnostic-only.
2. B1 and B2 tables exist with intervals clustered by game; cause tags are rule-computed and reproducible.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: predictions for each enemy seat separately (partners visible in double-open). Collisions and flags: outcome classes include bomb, mine and flag; flag reveal under rules v2 resolves the flag head. Caches: none.

## 门的盲区

- The ceiling test shows how much perfect beliefs are worth to the current search, not to a better search; the ledger explains errors but does not fix them.

## 范围

`tests/bl10`, `tests/verify/bl10-belief-error-ledger.py`, `docs/TICKET_BL10.md`, `docs/REPORTS/bl10-belief-error-ledger.md`, `ops/tasks/bl10-belief-error-ledger.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`; outputs in `data/derived/bl10/` CONTROLLER_PROVISIONED.

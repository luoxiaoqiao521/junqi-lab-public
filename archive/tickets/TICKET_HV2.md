# Ticket HV2 `hv2-learned-value`: a self-play-trained value term inside HV1's search, tested against frozen HV1 on held-out families (brief format 2)

Curriculum: stage 2 (double-open) and stage 3 (four-dark). HV1 (merged 2026-12-14) is the champion of both hidden modes. Its search is learned only in its beliefs; the leaf evaluation is still the hand-written DO1 evaluation, and in its held-out losses it lost a flag first in 83/96 (double-open) and 68/78 (four-dark) games. The user asked for the next step to be a new learned architecture built by the controller itself through iteration. HV2 keeps HV1's beliefs and search unchanged and adds a learned value term trained on HV1 self-play from training families only, then plays frozen HV1 on held-out families. The controller works this ticket directly (user, 2026-12-14). CONTROLLER_PROVISIONED

## 依据

- HV1 leaf evaluation「const auto u=do1::evaluate(p,team,cfg,false);」：`tests/hv1/selective.h:90`.
- HV1 frozen player API「class Player {」：`tests/hv1/frozen.h:49`.
- HV1 flag-first losses「新版在双明 83／96、四暗 68／78 个败局中先丢旗」：`docs/REPORTS/hv1.md:17`.
- Layout pools by family (split 0 fitting, 1 development, 2 final test)「v5::Deal deal(int split,int index) const {」：`tests/hv1/panel.h:61`.

## 待测

- Whether a learned, observation-only value term added to HV1's leaf evaluation beats frozen HV1 on held-out families in each hidden mode.

## 设计选择

- Generation 1 adds one component: two gradient-boosted classifiers over observation-only features of the search Position (the same belief Position HV1 searches), predicting whether the evaluating team, or the opposing team, loses a seat to a flag capture within H plies. The leaf evaluation becomes HV1's evaluation plus k times the difference of the two probabilities. H, k and the feature list are chosen on training and development data only and frozen before any held-out game. CONTROLLER_PROVISIONED
- Training data: HV1-vs-HV1 self-play on split 0 (fitting families) with fresh deal indices, plus HV1's earlier 640 training games; labels come from finished games only. Models are validated by family-held-out folds within split 0.
- Development: HV2 against frozen HV1 on split 1, at most three values of k, 64 deals per mode per value; no split-2 game is played before freezing.
- Search, beliefs, node budget and profiles are HV1's frozen ones; only the evaluation changes. HV2 code lives in `tests/hv2/` and includes HV1 headers without modifying them.

## 约束

- Red line 5 and C20: a player receives only its own Observation; features are computed from the belief Position built from that Observation; true identities are used only as training labels from finished games. An isolation test (enemy and partner hidden layouts swapped, as in HV1) must pass in both modes before any match.
- C14: leaf evaluation and capture extension are kept. C15: no guessed full layouts solved as if known.
- Red line 8: games, features and models stay in `data/derived/hv2/`; only code and aggregate evidence are committed. CONTROLLER_PROVISIONED
- Every run finishes within 60 minutes with a verdict; heavy runs use `tools/cpu_lock.py`.
- No product code changes.

## 做什么

1. Self-play generator, feature extractor, fitter and HV2 player under `tests/hv2/`.
2. Isolation test in both modes.
3. Fit, development selection of k, freeze (`tests/hv2/final.json`).
4. Held-out sequential test against frozen HV1; report.

## 验收（预登记）

1. Isolation: every swapped-truth case returns an identical choice in both modes.
2. Held-out test per mode on split 2, fresh indices starting at 2000, each deal played twice with teams swapped, pair score in quarters. GSPRT on pair scores with elo0=0, elo1=+60, alpha=beta=0.05 (bounds ±2.944), looked at after every 8 deals, at most 200 deals. HV2 wins a mode only if H1 is accepted there; reaching 200 deals without a decision is inconclusive.
3. Mean time per move reported for both players; HV2 above 1.5 times HV1 is flagged.
4. Ticket Fast and full checks exit 0.

## 结构变化（行为票）

- Seats, collisions, flags, caches: none in the core; HV2 is a test-tree player.

## 门的盲区

- One opponent (frozen HV1) and the human-layout library; no human opponents.
- Promotion to champion is not part of this ticket; it goes to the user.

## 范围

`tests/hv2`, `tests/verify/hv2-learned-value.py`, `docs/REPORTS/hv2.md`, `docs/TICKET_HV2.md`, `ops/tasks/hv2-learned-value.json`.

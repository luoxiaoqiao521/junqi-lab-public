# Ticket HV3 `hv3-root-belief`: a learned root belief over HV1's posterior, tested against frozen HV1 on held-out families (brief format 2)

Curriculum: stage 3 (four-dark); double-open is screened only. HV2 generation 1 (a learned leaf term) was rejected, and truth-injection diagnostics showed that HV1's beliefs, not its evaluation, are the limit (decisions 2026-12-14). The user asked the controller to build the new belief architecture itself, iterating, and to check direction with Gemini. HV3 changes only the root belief: once per decision, a multiclass model refines HV1's posterior for every hidden piece from observation-only features, followed by a per-seat projection to HV1's expected rank counts and constraint propagation; HV1's search is unchanged. This brief is written after the held-out run: the controller worked in an untracked scratch tree (now `build/scratch_voi/`) and recorded the preregistration (executable and model SHA-256, test rules) in `build/consult/hv3/prereg-hv3a-1.json` at 2026-12-14T14:52:25Z, before any split-2 game; the committed code is shown identical to the tested build by replay. CONTROLLER_PROVISIONED

## 依据

- HV1 root belief and residual refinement「inline void refine(Position& pos,const History& h,const Activity& a,const Forest& model,」：`tests/hv1/player.h:7`.
- HV1's search on the root Position「Search search{cfg,options,h.view.viewer,team_of(h.view.viewer),dark};」：`tests/hv1/player.h:86`.
- HV1 root Position used by HV2「Position root(const History& h,const Activity& trace) const {」：`tests/hv2/frozen_parts.h:24`.
- HV2's preregistered GSPRT「BOUND = math.log((1 - 0.05) / 0.05)」：`tests/hv2/match.py:15`.

## 待测

- Whether a learned root belief, stacked on HV1's posterior, beats frozen HV1 on held-out families in four-dark.

## 设计选择

- Features per hidden piece (`tests/hv3/belief.h`): HV1's root row and opening-prior row, HV1's public trace of the piece (moves, hits, defences, choice and omission likelihoods per rank, regret, combat support), geometry, and seat-relative context (percentiles of moves, attacks and top-rank mass within the seat; expected top-rank counts). Only the viewer's History and Activity are read.
- Model: LightGBM multiclass with init score log(HV1 row), so zero trees reproduce HV1; ranks outside HV1's support stay impossible. Then a per-seat Sinkhorn projection to HV1's expected counts and `constrain` (restoring the seat if infeasible). Runs once per decision at the root.
- Training rows: 500 HV1 self-play games per mode on split 0 (`data/derived/hv2/g1`); development rows: 200 new HV1 self-play games per mode on split 1 (`h1`). CONTROLLER_PROVISIONED Calibration (residual temperature, HV1 floor) was swept on development rows; temperature 1 and floor 0 were best.
- Development matches against frozen HV1 on split 1; split 2 only for the frozen candidate.

## 约束

- Red line 5 and C20: a player receives only its own Observation; truth is used only as training labels from finished games and in diagnosis runs. Isolation test (enemy and partner layouts swapped behind identical observations) must pass in both modes.
- C14: leaf evaluation and capture extension unchanged. C15: no sampled full layouts solved as if known.
- Red line 8: games, rows, models and ledgers stay in `data/derived/`; only code and aggregates are committed. CONTROLLER_PROVISIONED
- Every run finishes within 60 minutes with a verdict; heavy runs use `tools/cpu_lock.py`. No product code changes.

## 做什么

1. Belief, player, arena, dumper, self-play and fitter under `tests/hv3/`.
2. Isolation test in both modes.
3. Held-out sequential test (four-dark) and a replay identity check of the committed arena against the tested build.
4. Report.

## 验收（预登记）

1. Isolation: every swapped-truth case returns an identical choice in both modes.
2. Held-out test, four-dark, split 2, indices from 3000, each deal played twice with teams swapped, pair score in quarters; GSPRT elo0=0, elo1=+60, alpha=beta=0.05, looks every 8 deals, at most 200 deals. H1 accepted is a pass.
3. Mean time per move for both players; HV3 above 1.5 times HV1 is flagged.
4. The committed arena replays held-out games identically to the tested build (result, plies, moves and nodes per side).
5. Ticket Fast and full checks exit 0.

## 结构变化（行为票）

- Seats, collisions, flags, caches: none in the core; HV3 is a test-tree player.

## 门的盲区

- One opponent (frozen HV1) and the human-layout library; the belief model learns HV1's behaviour and may not transfer to other opponents.
- The brief is written after the held-out run (preregistration recorded separately, see above).
- Promotion to champion is not part of this ticket; it goes to the user.

## 范围

`tests/hv3`, `tests/verify/hv3-root-belief.py`, `docs/REPORTS/hv3.md`, `docs/TICKET_HV3.md`, `ops/tasks/hv3-root-belief.json`.

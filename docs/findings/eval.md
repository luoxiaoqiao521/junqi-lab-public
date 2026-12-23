# Evaluation findings

## Current best values
| Item | Value | Evidence |
|---|---|---|
| Promotion | tools/promote.py: fresh-seed GSPRT 0 vs +20 Elo, alpha = beta = 0.05, cap 900 games (>= 0.53 at cap) | HV14 confirmation passes; 300-game screen refused |
| Isolation | swap-truth test with positive control, cached by inference-code hash | HV14: 0/4180, control 1408/1408 |
| Evaluator | tests/p3b/eval_dj.py: DJ rules with passes, DJ-format policies both sides, GPU, about 4.5 s per game | smoke test 4 games in 0.3 min |
| Panel | per snapshot: HV14 64 pairs, HV13 (DJ anchor) 32, strong 16; stop line enforced by panel.py --plan | |

## Tried and failed, and why
- tac-hvm (2026-12-22): single-move playouts on human positions (human_vs_model.py): the control failed (random legal move vs model move +0.003 +- 0.050, n 300), so one playout per decision cannot rank moves at this n; only the choice rates are usable (big-piece attacks 22.5% vs human 17.7%, bomb recapture 46.7% vs 46.4%)
- rr2 (2026-12-21): held-out human layouts, same 200 deals: HV16 vs gen18118 0.485 +- 0.023, vs gen11916 0.576; gen18118 vs gen11916 0.656 -> our random-layout fine-tune gains do not transfer to human layouts
- rr1 (2026-12-21): random layouts, same 200 deals: HV16 vs gen18118 0.628, vs gen11916 0.704; HV15 vs gen18118 0.618, vs gen11916 0.698; gen18118 vs gen11916 0.633; HV16 vs HV15 0.551 (ladder vs gen18118: HV16 +90, HV15 +68, gen11916 -77)
- 20-pair checks to pick checkpoints: P3B seg5 picked at 0.60 on 20 pairs, screened at 0.508 on 150.

## Open questions
- DJ adaptive_eval and a rolling Elo league (H1) at our throughput.

- 2026-12-21 rr1/rr2: gains of our random-layout fine-tunes vs gen18118 vanish on held-out human layouts (HV16 0.628 random -> 0.485 human; DJ's own progress gen11916 -> gen18118 holds on both, 0.633 / 0.656). Evaluate and promote on held-out human layouts (data/derived/layouts-dj/human-eval.json).

- Traps met on 2026-12-22 (all fixed; details with file and line were sent to the overhaul, session f121c8): check pools for overlap as recorded AND as mirrored (431 of 1,117 test layouts had leaked into openings.npz); never choose training starts by what happened later; judge.snapshot()["moved"] is a string of 0 and 1; Batch.step has no resignation and rejects NO_ACTION for a running game; columns 6-7 of "cells" are coordinates and are not mirrored; piece_support is uint16; policy.predict returns loss/draw/win logits; board()["deployment_cells"] is unsigned.
- winner bug (2026-12-23): `observe(..., canonical=True)` counts teams from the FIRST seat, so `global[5]` is the wrong team when seat 1 or 3 moves first; a plain `observe()` gives the absolute team. It made the loss review and the match attack-library invalid. The self-test had compared two functions with the same error. Now `loss_review.judge_check()` compares moves and winners with the judge for all four first seats and rejects the old code. Rule: check a result against the judge, never against a second copy of the same reading.

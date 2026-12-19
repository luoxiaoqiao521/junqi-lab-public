# Evaluation findings

## Current best values
| Item | Value | Evidence |
|---|---|---|
| Promotion | tools/promote.py: fresh-seed GSPRT 0 vs +20 Elo, alpha = beta = 0.05, cap 900 games (>= 0.53 at cap) | HV14 confirmation passes; 300-game screen refused |
| Isolation | swap-truth test with positive control, cached by inference-code hash | HV14: 0/4180, control 1408/1408 |
| Evaluator | tests/p3b/eval_dj.py: DJ rules with passes, DJ-format policies both sides, GPU, about 4.5 s per game | smoke test 4 games in 0.3 min |
| Panel | per snapshot: HV14 64 pairs, HV13 (DJ anchor) 32, strong 16; stop line enforced by panel.py --plan | |

## Tried and failed, and why
- 20-pair checks to pick checkpoints: P3B seg5 picked at 0.60 on 20 pairs, screened at 0.508 on 150.

## Open questions
- DJ adaptive_eval and a rolling Elo league (H1) at our throughput.

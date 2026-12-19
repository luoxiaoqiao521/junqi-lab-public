# Controller's own plan (written before reading Gemini's)

Q1 small gains
1. Time-match by cap (cap cut free in hidden modes): C1w+JB at the cap that gives ratio <= 1.17. No waiver needed. (c1w sub-agent measuring.)
2. Bundle bin: parked components with gates passed go into one bundle screen; ablate afterwards only offline/decision-level.
3. Power booster: "changed-decision evaluation" — play the game with the champion, at decisions where candidate and champion differ, branch both moves and let the champion finish both (paired continuations, several seeds). Noise from unchanged decisions vanishes; power per CPU-hour rises roughly by 1/change-rate. Validate against past screens (HV5 vs HV3, JB) before trusting.

Q2 belief
1. Distribution match: belief + reply-choice model retrained on HV7 self-play (chosen layouts both sides) mixed with library games; the reply model is likely stale too (trained on older players).
2. Decision-weighted loss: weight each piece-row by the root-value change when its identity is flipped (value of information), computed from logged searches.
3. Root-level rank-count consistency (JB at root / joint projection) and particle posterior distillation (B7-0) for correlations.
4. Hard examples: late game, flag/bomb/mine, confident errors; calibration (ECE worsened 0.007 -> 0.027).
Fast iteration: oracle-agreement proxy (fraction of decisions where belief-search = truth-search move) validated against past candidates; cached rows; changed-decision evaluation.

Q3 search
1. Only changes that alter what is evaluated matter (compute flat): reply width 3 at equal time; reply model retrain; joint world samples at chance nodes instead of marginals.
2. Learned value from outcomes (C1w is step 1; then value net on HV7 self-play with TD labels).
3. Skip: TT/LMR/killers (save nodes, nodes worthless), ReBeL/CFR (4-player team game, cost).

Top 5: C1w screen -> changed-decision evaluator (validated) -> HV7 self-play data + belief/reply retrain -> B5-DO -> width-3 / joint samples at equal time.

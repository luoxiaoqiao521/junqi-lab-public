# B9 joint belief network on the GPU (PLAN_1219 P2), GPU line, session 88311a

## Goal and gate
- Goal quantity: per-piece NLL of hidden identities (decision-weighted: flag headquarters, marshal, bomb, engineer, reported separately), library deals, vs B7 a01vote on the same held-out split.
- Gate (PLAN_1219 P2): at least +0.06 nat over B7, with lo95 > 0 on key pieces; no regression on out-of-distribution games (E5, DeepJunqi, human games); inference at most 15 ms. Below +0.03 nat: stop adding belief complexity.
- B9 is a component for P3. It is not promoted on NLL alone.

## Step 0: architecture on B7's own data (no new games, no CPU lock)
Train on exactly B7's data and splits so the comparison isolates the structure gain:
- train tr04/tr12/tr2/tr3/tr4 (HV3 self-play, about 4,600 games, roots every 8 plies), calibration `cal`, held-out h6 (B7 h6 reference: +0.0598 per piece, +0.0771 per decision over b3-1).
- Inputs per root (tests/b7/fie/tape.py ROOT_DTYPE): `live` 75 hidden-slot tokens x 320 public features; `info` 100 pieces x 8; plus the event tape up to the root (9 int16 per ply).
- Model: tokens = 75 hidden slots (live features + slot/seat embedding + current-node embedding from the board geometry) + 25 own pieces + the last K events (temporal tokens). Interleave spatial self-attention over slots with attention to the event tokens (Ataraxos D.5). Joint output: an autoregressive decoder over the 75 slots in a fixed order. Each slot's decoder input is that slot's own encoder output plus the previously decoded rank, with no learned position matching (P0a lesson). Count constraints enter by masking ranks already exhausted in each seat's stock.
- Baseline arms on the same split: (a) B7 a01vote marginals (from its reports and the cached h6 numbers); (b) B9 encoder with independent per-slot softmax (structure gain without joint decoding); (c) B9 full autoregressive.
- Training: lerp-free AdamW (build/gpu/p0a_smoke.py), fastpath off, DirectML; 6-25M parameters; dropout 0.1 for OOD robustness.

## Step 1: data scaling (needs a C++ dump on the CPU, coordinated with trunk 134028)
Dump j1 (HV8 self-play) and MX1 league records into the same raw format. tests/b7/fie/dump.cpp reads hv2 Record files, so league records (fw1 Rec format) need a reader. Current champion only, per the user's ruling: the dataset manifest lists the generating policy per game.

## Isolation
Labels come only from dump.cpp (referee translation unit). The model sees only public arrays. At play time, a swap-truth test (same observation, same output) must pass before any arena use.

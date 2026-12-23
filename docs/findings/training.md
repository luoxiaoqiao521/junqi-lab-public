# Training findings

## Current best values
| Item | Value | Evidence |
|---|---|---|
| Trainer | DeepJunqi move_train, unchanged, on venv-rocm | about 12k games/h vs about 3.7k for our ppo.py (2026-12-19) |
| Rules | DeepJunqi's rules as they are, passes on (user ruling 2026-12-19) | gen18118 was trained with passes |
| Settings | the config stored in the warm-start checkpoint (ops/reference/dj-gen18118-train.json), passes on | djt2 (passes off) update 1: draws 7.5%, entropy 1.83; djt3 running |
| Minibatch | 512 (2048 runs out of memory on 16 GB) | pilot2 |
| Fine-tune that worked | djw1: our ppo.py, lr 1e-6, 3.3k games from gen18118 -> HV14 | +32.9 Elo, 450 pairs vs HV13 |

## Tried and failed, and why
- night-1223 (2026-12-23): Night run (tools/nine_hours.py): network n1223 (djh1 + 29 updates) with 48 layouts found by swapping pieces beat djh1 with 48 library layouts by +0.181 +- 0.010 over three opponents, 900 deals each, gen11916 alone +0.084 +- 0.016. NOT ADOPTED: none of the 48 layouts is in the library, and the user plays layouts of the library only. Network alone, both sides on the same kind of layouts: +0.030 +- 0.011, of it +0.087 against its parent, outside models +0.002 +- 0.015: again no proven gain outside. The last match (complete player with search) was dropped after 99 of 400 games
- nine-hours (2026-12-23): nine-hours: superseded before any training by the plan night-1223 (same runner tools/nine_hours.py); only 4,096 games of its layout search had been played, and they continue there
- djt3 (2026-12-23): djt3 (closed late, 2026-12-23): no strength result; stopped after 14 updates and replaced by djt4, whose learning rate is scaled to one GPU
- djt4 (2026-12-23): djt4 (closed late, 2026-12-23): checkpoint_0044 confirmed 0.5906 +- 0.0146 against HV14 over 450 pairs and became HV15; details in the djt4-screen entry
- gen-loop (2026-12-22): Generation 3 (last fine-tuning round, 9 million moves per branch from djh1), 2026-12-22: longreturn confirm gain +0.0133 +- 0.0113 over 450 deals (base +0.060 +- 0.015, gen18118 +0.006 +- 0.021, gen11916 -0.026 +- 0.022); attack +0.0078 +- 0.0145 in the screen, 0.503 +- 0.015 in the direct match. Not adopted. All three generations beat the parent by about 0.06 without a proven gain against outside models: fine-tuning against ourselves does not transfer.
- tac-openings (2026-12-22): openings A/B moved into tools/generation.py generation 1 (plan gen-loop); no separate run
- djh1 (2026-12-21): 14 updates on human layouts (80% human-train, 20% random) from HV16: vs HV16 0.586 +- 0.023, vs gen18118 0.508 +- 0.022 (200 pairs each, held-out human layouts, seeds 82200-82399); paused 2026-12-21 04:30Z by the user, resumable from build/djtrain/djh1/latest.pt
- s16c (2026-12-21): cool2 from HV16 stopped twice (search candidate, then rr2 finding); no result
- s16 (2026-12-21): arm A (djt4 control, 30 updates from djt4 ckpt 58) flat about 0.52 vs HV15; arm B (grad-accum 4 + lr 3e-6) stopped at update 2 as predicted null (Adam sqrt rule, f8 review) - no evidence either way
- s16b (2026-12-21): soup alone no gain (0.504 / 450 vs HV15); lr cooldown 1.25e-6 -> 1e-7 over 40 updates + soup of last 10 snapshots: 0.5328 +- 0.014 / 450 vs HV15 -> HV16 (random layouts only; does not transfer to human layouts, see rr2)
- djt4-screen (2026-12-20): djt4 (DJ move_train, gen18118 config, lr/8, 1 GPU, passes on) checkpoint_0044 after 67.6k games: 0.5906+-0.0146 over 450 fresh pairs vs HV14 (+63.6 Elo), 0.676 vs gen18118 -> HV15
- djt2 (2026-12-19): djt2 (gen18118 config, passes off) looked healthy for 3 updates (draws 7.5-8.1%, entropy 1.83-1.88) but was stopped: the user ruled to follow DeepJunqi's rules as they are, passes included; replaced by djt3
- prod1 (our ppo.py, lr 1e-5): regressed to 0.426 vs HV14 at iteration 30; entropy 2.1 -> 1.27.
- djt1 (DJ trainer with settings from an older doc: 128 games/update, 50% frozen, no draw penalty): regressed to 0.398 vs HV14; training draws 55%, entropy up to 2.4.

## Open questions
- Does djt2 hold gen18118's level and then gain on one GPU (8x fewer games per update)?

- gen-loop g1 (2026-12-22): self-play branch (13 updates on human layouts from djh1) beat djh1 0.5611 +- 0.015 over 450 deals and became the loop base, but vs outside models on 200 deals it scored gen18118 0.521 (djh1 0.553) and gen11916 0.625 (djh1 0.625): no gain shown there. The openings branch is INVALID: my CPU port stopped the whole batch when the first mid-game start reached max_plies, so unfinished games were scored as draws (update 7: 561 draws, 44 real). Fixed in D:/junqi-dj-tac with a regression test; plain self-play is unaffected (bit-identical rollouts).
- gen-loop g1 follow-up (2026-12-22): REVERTED. On 450 fresh deals each, g1-selfplay vs djh1 on the same deals: gen18118 0.518 vs 0.547, gen11916 0.589 vs 0.623; mean -0.0314 +- 0.0157. Beating the parent (0.561) did not mean getting stronger: more plain self-play at this lr specializes. The exploiter (8 updates, lr 5e-6) reached only 0.515 +- 0.021. The loop now selects on the mean gain over the base, gen18118 and gen11916.

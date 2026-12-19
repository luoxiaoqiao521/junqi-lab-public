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
- djt2 (2026-12-19): djt2 (gen18118 config, passes off) looked healthy for 3 updates (draws 7.5-8.1%, entropy 1.83-1.88) but was stopped: the user ruled to follow DeepJunqi's rules as they are, passes included; replaced by djt3
- prod1 (our ppo.py, lr 1e-5): regressed to 0.426 vs HV14 at iteration 30; entropy 2.1 -> 1.27.
- djt1 (DJ trainer with settings from an older doc: 128 games/update, 50% frozen, no draw penalty): regressed to 0.398 vs HV14; training draws 55%, entropy up to 2.4.

## Open questions
- Does djt2 hold gen18118's level and then gain on one GPU (8x fewer games per update)?

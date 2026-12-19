# Flywheel r1 ledger (controller c04150) — HV8 self-play, C1w leaf refit with per-seat features

Goal quantity: paired score vs HV8 (both chooser). Prereg tests/fw1/prereg.json (written before any gate fit).
Outputs (local only): D:/junqi-lab/build/fw1/, records data/derived/fw1/j1/.

## Step 0: tooling and checks (exe fw1b sha 8872b53e..., HV8 compile profile = tests/c1w/build.py)
- parity: 8 HV8-vs-HV5 chooser games (split 2 9500-9503, both seatings) replayed in fw1b give the same moves_fnv as
  HV8's confirmation run build/c1w/runs/h7.jsonl: 8/8 identical.
- xcheck: shortlist copy (XSearch, exploration only) = C1w choice on 300 decisions (h5 2400-2499, 1/3 at half cap):
  300/300 identical.
- extraction: j0 14400-14419 with fw1b gives the 37 features and 6 label/key columns of build/c1/rows/fd_al.f32
  exactly (max diff 0.0, 6,646 rows); per-seat columns non-degenerate (sd 1-43).
- smoke self-play 20000-20063 (64 games, 61 s, 32 threads): 0 fallbacks, 23 mixed games, 148 explored moves
  (2.3 per game), mean 178 plies, results 30/27/7 (team0/team1/draw), 139 ms/move.

## Step 1: self-play batches (split 0, j1)
| batch | deals | games | minutes | notes |
| s0 | 20000-20063 | 64 | 1.0 | smoke |
| b1 | 20064-23663 | 3,600 | ~55 | running at the time of amendment 1 |

## Amendment 1 (before any gate fit; tests/fw1/prereg.json amendment_1)
- User (via copy session cd3f0a): the expected value of the full round (about 0.25 x 3 = +0.8 points) is below the
  +3 points needed, so it should not take CPU ahead of N9. Batch b2 is cancelled. The gate runs once on j0 + j1
  20000-23663 as a zero-extra-game probe (P11). The pass rule is unchanged.
- Deviation recorded: only C1w seats explore (HV5 neighbour seats do not).
- The first smoke fit was killed under CPU contention (LightGBM 8 threads vs 32 self-play threads); fits now run under cpu_lock.
| b1 | 20064-23663 | 3,600 | ~57 | done; with s0: 3,664 games, mixed 25.1%, results team0 1,464 / team1 1,606 / draw 592 / truncated 2 (code 4 = ply cap, scored 0.5 as in C1w's rows), 2.35 explored moves per game, 0 fallbacks |

## Step 2: P11 gate (build/fw1/gate.json; j1 3,664 games 633,259 pairs; j0 3,506 games training only)
- Extraction: j1 1,266,518 rows, j0 1,050,032 rows (= C1's fd_al count), 0 dropped. Fits under cpu_lock, 4 processes.
- C1w on j1 (out of sample): win xent 0.52901, lambda_cal 25.28.
| candidate | win xent | vs C1w % (SE, lo95) | library | chooser | pure | mixed |
| A37 (j1 folds + j0) | 0.52374 | +0.996 (0.119, +0.796) | +0.70 | +1.31 | +0.94 | +1.16 |
| V2 (j1 folds + j0) | 0.52334 | +1.071 (0.122, +0.870) | +0.86 | +1.29 | +0.99 | +1.31 |
| A37 j1 only | 0.52442 | +0.868 (0.173) | +0.45 | +1.30 | +0.71 | +1.35 |
| V2 j1 only | 0.52391 | +0.965 (0.177) | +0.69 | +1.25 | +0.81 | +1.44 |
- Per-seat part (V2 vs A37): +0.076% (SE 0.049, lo95 -0.006).
- Decision (prereg): candidate V2, +1.071% < 1.4% -> FAIL. No games. Per-seat part closed (no measurable gain).
- Kept: the refresh part (~+1.0%, about +2.2 points at the C1w rate) is a package component for the next four-dark
  leaf screen (N6, with PD1 if it passes); larger on chooser layouts (+1.3%) than library deals (+0.7%), consistent
  with C1w having been fitted on library-deal games (HV8 known weakness 0.591 vs 0.544).
- Data j1 20000-23663 kept for N6. JB step 1 not run (conditional on P11, ruling d1-jb-1218).

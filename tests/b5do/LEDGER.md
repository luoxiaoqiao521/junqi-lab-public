# B5-DO ledger (sub-agent b5do; branch claude/b5do; worktree D:/junqi-lab/.claude/worktrees/agent-a8291947b90228454)

Resume: read prereg.json, this file, then `ls D:/junqi-lab/build/b5do/runs`. Runs are named; a run name that exists
is done (run.py refuses to overwrite). Self-play records: data/derived/hv2/j2 (Record::save refuses overwrite).

| step | status | evidence |
|---|---|---|
| 0 build | done | build/b5do/b5d1.exe sha b5d56d6a..., stamp b5d1.build.json (HV6 headers checked vs m1a.build.json) |
| 0 prereg | done | tests/b5do/prereg.json committed before any game or fit |
| 1 reproduction | PASS | runs/repro1: split 2 4000-4015, 32/32 games identical to m1a.exe build/s2/p.jsonl (result, units, plies, first_loss, moves, nodes both sides) |
| 1 g3 table | done | build/b5do/g3_deals.jsonl: 2,000 records 3500-5499 replayed from their deals, results match; header identical to build/an/j0_deals.jsonl |
| 1 j2 calibration | done | runs/self-0: 30000-30063, 64 games, lock hold 33.7 s -> 6,833 games/h; 101.3 ms/move, 1,243 nodes/move; results 25/34/5/0 (T0/T1/draw/trunc) |
| 1 j2 batches | rerunning 2026-12-18 | prereg size rule gives floor(0.8 x 60 min x 6,833/h) = 5,466, i.e. batches of 5,466 + 470 to reach 35999; scheduling deviation (no data effect): split into 3 lock runs of <= 1,979 games (about 18 min each, below cpu_lock's 1200 s hold warning so jb can interleave): self-1 30064-32042, self-2 32043-34021, self-3 34022-35999. Range and total (30000-35999, 6,000) unchanged |
| 2 chooser port test | PASS | tests/b5do/chooser.py on j0 four-dark (build/b5do/porttest) reproduces B5-0 exactly: combined cross-fit 0.1629, 89 chosen, chosen.txt sha 6afcd285 (= B5-0) |
| 1 j2 self-1 | INTERRUPTED (machine shutdown, 2026-12-17) | self-1 30064-32042 killed before finishing; 0 rows, 0 records written (records are saved only at batch end; data/derived/hv2/j2 holds 64 = self-0 only). Partial files renamed runs/self-1-interrupted.{jsonl,err}. Deals 30064-32042 never produced data: rerun them unchanged |

## Deal ranges used so far
- split 2 4000-4015 (reproduction only; used HV6 confirm deals, not a comparison)
- split 0 30000-30063 (j2 calibration, 64 games kept as data); split 0 30064-32042 started and killed, no data
- untouched: split 0 30064-39999 data, split 1 16500-16949 (screen), split 2 8500-8949 (confirm), split 1 15250-15399 (anchor)

## Exact next step on resume (worktree above, branch claude/b5do)
1. `ls D:/junqi-lab/data/derived/hv2/j2 | wc -l` must be 64; if more, a batch finished after this note: check its runs/*.jsonl line count before continuing.
2. Run (each a separate cpu_lock run, about 18 min): `python tests/b5do/run.py arena self-1 self 30064 32043`, then `... self-2 self 32043 34022`, then `... self-3 self 34022 36000`.
3. `python tests/b5do/run.py selftable` (j2 table), cross-check with `arena table j2 30000 36000` (same rows), then `python tests/b5do/chooser.py`.
4. If combined/selected cross-fit two-seat gain < 0.03: stop and report. Else write tests/b5do/pins.json {"chosen_txt_sha256": ...} and the expected effect (0.8 x cross-fit) here, commit, then `run.py arena check1 check`, then screen waves `run.py arena w1 play hv6 1 16500 150` / `stats w1` (w2 16650, w3 16800 only if CONTINUE), confirm `play hv6 2 8500 450`, anchor `play hv1 1 15250 150`.
| resume 2026-12-18 | running | machine back; self-1 30064-32042, self-2 32043-34021, self-3 34022-35999 relaunched unchanged (one chained background command, each a separate cpu_lock run) |
| 1 j2 self-1 | done | 30064-32042, 1,979 games, lock hold 3,002 s (<= 60 min); nodes/move 1,245; results 917/871/188/3. Finding: ms/move rises within the process at constant nodes (quarters 104 / 197 / 392 / 622 ms), 28 of 33 threads waiting (likely heap/thread-local growth over ~60 games per thread; memory 5.7 GB). Data unaffected (node budget, deterministic); screens are 9-28 games per thread like m1a's s2p (900 games in 836 s) |
| 1 j2 rest | rescheduled | chained self-2 blocked (placeholder) before it started; remaining 32043-35999 run as 10 lock runs of <= 396 games (self-2a..self-2j) to stay in the fast regime; range and total unchanged |
| 1 j2 rest | done | self-2a..self-2j 32043-35999, 396 games each, 193-222 s per lock run (about 7,200 games/h). j2 total 6,000 games 30000-35999: results 2,765/2,659/568/8 (T0/T1/draw/trunc), nodes/move 1,245; build/b5do/j2_deals.jsonl identical to an independent replay of the 6,000 records (`arena table j2`) |
| 2 chooser | done | g3 1,998 + j2 5,992 = 7,990 finished games; cross-fit two-seat gain: layout +0.1425 (CI 0.106-0.180), feature +0.1045, combined +0.1334 -> rule `layout` (beats combined by 0.0046 per seat > 0.002); 89 of 883 R1-R4 candidates; overlap with the B5-0 four-dark list 19/89; chosen.txt sha 97b8c195 pinned in tests/b5do/pins.json. Stop rule (< 0.03) not met -> continue |
| 4 expected effect | written before any check or screen | 0.8 x 0.1425 = +0.114 team score (score 0.614), prereg planning range 0.53-0.65; required 0.53; 450 pairs detect about +3 points |
| 3 checks | PASS | runs/check1: 48/48 enemy truth swaps identical incl. repeat (16 per class), 44 with collision contacts; visible own-layout controls changed 30/32; chooser 40,000 repeats identical, 89/89 rows used; chosen fnv 7323486324006107489 |
| 4 screen wave 1 | CROSSED | runs/w1: split 1 16500-16649, 150 pairs: 0.6517 +- 0.0259, z 5.86 >= 2.91 (W/D/L units 174/43/83 games); ms/move 95.0 vs 101.1 (ratio 0.940), nodes 1,227 vs 1,231; manipulation: candidate rows 100% in chosen (83 distinct), opponent rows 100% in split-1 pool, one chosen fnv. Waves 2-3 not run |
| 4 confirm | PASS | runs/confirm: split 2 8500-8949, 450 pairs: 0.6233 +- 0.0155, z 7.98 (>= 0.53, >= 1.645), about +88 Elo; ms/move 169.4 vs 184.1 (ratio 0.920), nodes 1,238 vs 1,233; candidate rows 100% in chosen (89 distinct), opponent rows 100% in split-2 pool |
| 4 anchor vs HV1 | done | runs/anchor: split 1 15250-15399, 150 pairs: 0.685 +- 0.025 (HV6 library-dealt vs HV1: 0.542); ms/move 101.8 vs 104.0 (ratio 0.979), nodes 1,244 vs 1,835 |
| status | complete | all preregistered steps done; promotion is the user's call (see RESULT.md) |

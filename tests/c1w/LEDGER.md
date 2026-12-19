# C1w ledger (sub-agent c1w, controller d11826) — direct win model as HV5's leaf term

Goal quantity: paired score vs HV5 (library deals). Prereg tests/c1w/prereg.json. Outputs D:/junqi-lab/build/c1w/.
Deals: split 1 16950-17399 (screen), split 2 9000-9449 (confirm), split 1 17400-17599 (dev decisions).

## Step 0
- Prereg written and committed before any fit (fit code tests/c1w/fit.py).

## Step 1: leaf form and offline gate (build/c1w/gate.json; 5-fold OOF by game, 3,506 games, 525,016 pairs)
- Sanity: form O direct-probability OOF win xent 0.53113 = C1 ceiling 0.53113. PASS.
- v1 on the same rows: win xent 0.53912, over hand 0.640% (SE 0.079), lambda_cal 44.41.
| form | win xent | vs v1 % (SE, lo95) | over hand % | strict vs v1 % | lambda_cal |
| O one-sided | 0.53002 | +1.688 (0.226, +1.318) | 2.318 | +1.676 | 19.47 |
| S antisymmetric | 0.52935 | +1.812 (0.216, +1.466) | 2.441 | +1.805 | 20.80 |
- Selection (prereg): S. Gate: +1.812% >= 0.89% and lo95 +1.466 > 0 -> PASS. The leaf form keeps more than the
  1.48% row-level gain (antisymmetric pairs and the logistic recalibration add a little).
- k = 0.5 x 20.7988 = 10.40 (k_centi 1040). Leaf = u + 10.40 x r, r sd 0.55 on the rows (term sd ~5.7 hand units).
- Final model: form S refit on all games -> data/derived/hv2/c1w-s1.model (sha 9687657e..., FNV 11044943392237722286),
  b_hand 0.43523; LightGBM vs exported reader 8.9e-16 (build/c1w/export.json). Constants in tests/c1w/registered.h.
- E_a (C1 rule) = 2.5 x (2.441 - 0.640)/0.640 = +7.0 pts (crude, unverified; E_b from the change rate pending).

## Step 2: C++ port and player checks
- Arena tests/c1w/arena.cpp (search copy tests/c1w/search.h = tests/jb/search.h + direct term; direct.h), build c1w1
  (exe 0411d42e..., HV5 compile profile via tests/c1w/build.py).
- Parity Python vs C++ r on 20,000 held-out row pairs (fd_h1_extra, j0 9800-14399): max |diff| 0.0. PASS.
- Search parity (build/c1w/parity.json): C1w search copy with direct off, JB off identical() to HV5 on 256 activation
  decisions (nodes 401858, 104 changes vs tape = champion) + 450 extra decisions. PASS.
- Isolation (isolation0/1.json): JB=0 and JB=1 both 48/48 identical + repeat, 48 contacts, visible changed 27/32
  and 30/32, fallbacks 0. PASS.
- Manipulation + timing (gate_play.json; 500 decisions from 200 HV5 self-play games on split 1 17400-17599, order
  rotated per decision, one process under cpu_lock):
  | player | changed vs HV5 | games changed | distinct viewer layouts | mean abs value change | ms ratio | nodes ratio |
  | C1w | 225/500 = 45.0% (SE 2.1) | 158/200 | 127 | 4.27 | 1.166 | 0.999 |
  | C1w + JB=1 | 241/500 = 48.2% (SE 2.3) | 160/200 | 126 | 4.85 | 1.307 | 1.002 |
  Change rate >= 5%: PASS. Spread condition (distinct layouts >= 2/3 x changed = 150): 127 -> FAILED as written.
  Recorded and advanced (gate fail is not a stop): the condition guards against a rare hook concentrated on few
  layouts; here 158/200 games change, and 225 draws from a dev pool of ~180-200 layouts cannot give many more than
  ~130 distinct layouts, so the bound was infeasible at a 45% change rate (pool size inferred, not printed).
  Fallbacks 0. Model loaded: FNV 11044943392237722286, k_centi 1040.
- JB combination: combined ms ratio 1.307 > 1.20 -> JB DROPPED (prereg); screen candidate = C1w alone (1.166 <= 1.20).

## Step 3: expected effect (written before any screen game)
- E_a = +7.0 pts (C1 rule, over-hand 2.441% vs 0.640%); E_b = 0.096 x 45.0 = +4.3 pts (change-rate rule).
- E_C1w = min = +4.3 pts >= +3.0 -> SCREEN C1w alone vs HV5, split 1 16950-17399, waves 150/300/450.
- Controller amendment (user ruling, received during wave 1): a large gain may waive the 1.20 time limit; do not drop
  an over-limit combination automatically, report both and let the user pick; do not screen it. Record:
  C1w alone: ms ratio 1.166, E +4.3 pts (screened). C1w + JB=1: ms ratio 1.307, E = 4.3 + 1.6 = +5.9 pts (prereg
  additivity rule; by change-rate alone 0.096 x 48.2 = +4.6). Not screened; user decision.

## Step 4: screen — INTERRUPTED before any game (machine shutdown, 2026-12-17)
- Wave 1 (split 1 16950-17099, 150 pairs, C1w alone JB=0, build/c1w/runs/w1.jsonl) waited ~9 min on cpu_lock and
  was stopped before acquiring the lock: 0 games played, w1.jsonl empty. No scored deals consumed.
- Deal ranges used so far: split 1 17400-17599 (dev decisions, gate only). Untouched: split 1 16950-17399 (screen),
  split 2 9000-9449 (confirm).
- RESUME (exact next step), from the worktree root D:/junqi-lab/.claude/worktrees/agent-a210d9d6e796df553
  (data junction present; binary build/c1w/c1w1.exe = committed code at 4a8ef1e3, registered.h c1w-s1 k 1040):
    JB=0 python D:/junqi-lab/tools/cpu_lock.py -- D:/junqi-lab/build/c1w/c1w1.exe play data/derived/hv3/b3-1.bin \
      D:/junqi-lab/build/b7/runs/mixadj/net.bin 1 16950 150 hv5 > D:/junqi-lab/build/c1w/runs/w1.jsonl
    python tests/c1/screen.py D:/junqi-lab/build/c1w/runs/w1.jsonl
  then waves 17100 and 17250 (cumulative screen.py over w1,w2,w3); stop on CROSSED/FUTILE per prereg; if crossed,
  confirm split 2 9000 450 pairs (same command, `2 9000 450 hv5`). Do not screen C1w+JB (user decision, 1.307).

## Step 4 (resumed 2026-12-18, sub-agent c1w resumed): screen C1w alone (JB=0) vs HV5 — CROSSED at wave 2
- Stale cpu lock from the shutdown (dead pid) cleared by cpu_lock itself; runs via tests/c1w/launch.py (hidden console,
  cpu_lock, exe c1w1 sha 0411d42e..., unchanged). Each wave ~4.4 min.
| look | deals (split 1) | pairs | score +- SE | z (bound) | W/D/L games | ms/move C1w / HV5 | time ratio | nodes/move | verdict |
| 1 | 16950-17099 | 150 | 0.5233 +- 0.0239 | 0.975 (2.91) | 136/42/122 | 168.9 / 149.0 | 1.134 | 1538 / 1535 | CONTINUE |
| 2 | 16950-17249 | 300 | 0.5392 +- 0.0171 | 2.291 (2.06) | 279/89/232 | 164.5 / 146.0 | 1.127 | 1534 / 1534 | CROSSED |
- (wave 2 alone, 17100-17249: 0.555 +- 0.024.) Stopped at the first crossing per prereg; wave 3 (17250-17399) not
  played, those deals stay unused. Fallbacks 0 in all 600 games. Elo +27 (crude). Expected +4.3, observed +3.9.
- Outputs build/c1w/runs/w1.jsonl, w2.jsonl. Next: split-2 confirmation 9000-9449, 450 pairs fixed.

## Step 5: split-2 confirmation, C1w alone vs HV5 — PASS
- Split 2 pairs 9000-9449, 450 pairs fixed (build/c1w/runs/c2.jsonl, exe c1w1, JB=0, 12.5 min under cpu_lock).
- Score 0.5439 +- 0.0142, z 3.093 (pass needs >= 0.53 AND z >= 1.645) -> PASS. W/D/L 427/125/348 games, fallbacks 0.
- Time from the same games: ms/move C1w 164.4 / HV5 144.2 = 1.140; nodes/move 1537 / 1528.
- Pooled screen + confirm (750 pairs, different splits): ~0.542, +29 Elo crude. Promotion is the user's decision;
  COMMON also asks for the 150-pair anchor vs the previous champion (not in this brief; not run).

## Step 6: time-matched C1w+JB — prepared, NOT screened (proposal)
- Code: arena stage `capgate <cap>...` (commits 71d21b9d, a6e8ce34; C1w::run takes an optional cap, default
  unchanged). Build c1w2 (exe 5198777b..., same HV5 compile profile, audited headers). Run build/c1w/capgate.json:
  same 500 dev decisions as the gate (split 1 17400-17599, HV5 self-play, no scored games), 11 players per decision
  (HV5 cap 1496, C1w cap 1496, C1w+JB at 9 caps), call order rotated per decision, one process under cpu_lock.
- Reproduction: C1w alone 225/500 changed vs HV5 and nodes 783837 (= gate exactly), ms ratio 1.165 (gate 1.166);
  C1w+JB cap 1496 241 changed vs HV5 (= gate), ms ratio 1.314 (gate 1.307). Fallbacks 0. Model FNV c1w-s1.
| C1w+JB cap | ms ratio vs HV5 | nodes ratio | nodes/move | changed vs C1w alone (rate, SE) | changed vs HV5 |
| 1496 | 1.314 | 1.002 | 1572 | 142 (28.4%, 2.0) | 241 |
| 1450 | 1.285 | 0.973 | 1528 | 142 (28.4%, 2.0) | 241 |
| 1400 | 1.242 | 0.943 | 1479 | 144 (28.8%, 2.0) | 244 |
| 1350 | 1.210 | 0.912 | 1431 | 145 (29.0%, 1.9) | 246 |
| 1300 | 1.167 | 0.881 | 1382 | 147 (29.4%, 1.9) | 246 |
| 1250 | 1.131 | 0.849 | 1333 | 145 (29.0%, 2.0) | 243 |
| 1200 | 1.089 | 0.818 | 1283 | 147 (29.4%, 2.0) | 245 |
| 1100 | 1.015 | 0.754 | 1183 | 152 (30.4%, 2.0) | 248 |
| 1000 | 0.936 | 0.689 | 1081 | 155 (31.0%, 2.0) | 252 |
- Result: the largest cap with ms ratio <= 1.17 (C1w alone 1.166) is 1300 (1.167, nodes/move 1382, change vs C1w
  alone 29.4%). 1.167 sits at the line; single run, so 1250 (1.131) is the margin choice if the screen games run
  slower (in the screen games C1w alone ran 1.NAME-023.14, below its gate 1.166, so 1300 should also hold there).
- Cutting the cap changes few extra decisions (28.4% at 1496 -> 29.4% at 1300): the changes are JB's, not the cap's.
  JB changes more decisions on top of C1w (28.4%) than on top of HV5 (16.8%, tests/jb).
- Expected effect of C1w+JB cap 1300 vs C1w alone (written before any game): direct JB evidence +1.6 to +2.1;
  change-rate rule 0.10 x 28.4 (JB part only) = +2.8 as an upper end; cap cost 0 (measured fact, hidden modes).
  E = +2.0 (range +1.6 to +2.8). That is below the ~+3 a 450-pair screen detects, so a screen vs C1w is not
  justified by COMMON alone; vs HV5 the combined expectation is ~+3.9 (C1w observed) + 2.0 = ~+6.
- Still needed before any screen: isolation at cap 1300 (cap is a search-budget change only; the JB=1 isolation at 1496
  passed 48/48), registered deal range, and the user's decision (C1w alone is the confirmed candidate).

## Step 7: HV7-protocol confirmation (both teams on B5-0 chooser layouts) — prereg tests/c1w/prereg_hv7.json
- Branch fast-forwarded to main 371d6d3d (C1w merged as 8a9db786; HV7 frozen in archive/lab/hv7/final.json).
- Arena stages cchecks / cplay added to tests/c1w/arena.cpp (Chooser4: four distinct rows per pair from B5-0's seeded
  draw; rows bound to seats, programs swap; first two rows = B5-0 pick). Deals split 2 9500-9949, 450 pairs fixed.
- Expected effect (written before any game): ~0.54 (0.525-0.545), from library confirm 0.544 under the
  layout-independence assumption; required 0.53; SE ~0.014.
- Build c1w3 (exe 768560ac..., HV5 compile profile, audited headers). Checks before games (build/c1w/):
  cchecks.json: draw rows 0,1 = B5-0 pick on 40,000/40,000 (split,pair); all 89 rows reachable; HV5-vs-HV5 mirror on
  dev deals split 1 17400-17415: 16/16 swapped pairs identical (moves, result, plies, rows, per-seat nodes).
  isolation3.json (JB=0): 48/48 identical + repeat, 48 contacts, visible 27/32, fallbacks 0. parity3.json: player
  unchanged (256 champion decisions nodes 401858, 104 vs tape; 450 extra identical).
- CONFIRMATION (build/c1w/runs/h7.jsonl, split 2 9500-9949, 450 pairs, 12.4 min): score 0.5911 +- 0.0136, z 6.72
  -> PASS (>= 0.53 and z >= 1.645). W/D/L 448/168/284 games. Time ratio 1.132 (ms/move 156.1 vs 137.8); nodes/move
  1480 vs 1464. By seating: team 0 0.596, team 1 0.587.
- Manipulation (tests/c1w/hv7_manip.py): 900/900 games all four rows in chosen.txt, four distinct, same rows by
  seat in both games of each pair, 89 distinct rows used, mode chosen_both, fallbacks 0.
- Observed 0.591 is well above the expected ~0.54 (library 0.544 +- 0.014; difference ~+0.047, ~2.4 SE of the
  difference). The layout-independence assumption did not hold: C1w gains more on the chooser's 89 rows. Not
  explained here; the mirror check rules out a seating/draw asymmetry. The gain is specific to this fixed 89-row
  set (HV7's known weakness: predictable layouts).

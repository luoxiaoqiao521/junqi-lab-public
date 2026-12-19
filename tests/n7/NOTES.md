# N7' skeleton notes (session 0eb6fd, branch codex/n7-skeleton, base 6c2ebf2f)

Files: `search.h` (copy of tests/c1w/search.h plus `Plan`), `arena.cpp` (includes tests/fw1/arena.cpp with its
main renamed; stage `unit` only), `build.py` (copy of tests/fw1/build.py, outputs build/n7), `config.json`
(skeleton values, not tuned; missing key refuses to start).

Plan (plan.on):
- stage 1: all root actions at depth 2 as HV8; keep the best `keep_value` by depth-2 value plus the best `keep_voi`
  of the rest by myopic VOI = expected drop of the viewer's enemy-row entropy over the action's public outcomes;
- stage 2: HV8's deepening on that shortlist, but once our next own decision (relative ply <= own_ply) is
  inside the horizon (complete >= own_ply+2), an iteration that its growth ratio says cannot finish is not
  started; the remaining budget goes to repeat passes at the last complete depth that widen our own decision by
  `widen_step` up to `widen_max`. Only complete passes commit; widened records are re-forecast (subtree memory
  dropped). In-tree conservation (tests/jb/conserve.h) is on via `conserve`.

Unit run (sk3, exe 101d80e6..., 12 generated roots with a shared public prefix of 1-17 plies, serial,
70 s; build/n7/unit_sk3.json):
- U0 plan off == HV8 (C1w::run), bit-identical choice incl. nodes/hits: 12/12.
- U1 plan on, truth swap (partner / enemies / all others) and repeat: 12/12 identical; root beliefs equal.
- U3 conservation counters: 70,459 settlements, 4,905 tilts (no exceptions).
- U2 by cap (mean of 12): committed work rises with cap in 12/12 for N7'.

| cap | HV8 depth | N7' depth | HV8 spent/committed | N7' spent/committed | N7' widen passes | ms/unit N7'/HV8 |
|---|---|---|---|---|---|---|
| 1496 | 4.08 | 4.75 | 1496 / 856 | 1445 / 911 | 0.17 | 0.97 |
| 3000 | 4.75 | 5.42 | 3000 / 1804 | 2772 / 1867 | 0 | 1.12 |
| 6000 | 5.42 | 5.67 | 6000 / 3764 | 5389 / 3215 | 0.25 | 1.21 |

Findings (unit roots only; these are opening positions from generated layouts, not game positions):
- HV8 discards ~40% of its budget in the aborted last iteration (committed 856 of 1496).
- At its real cap HV8 completes depth ~4 in these positions; our next decision (relative ply 4) has leaders only
  at depth >= 6, so in the opening HV8 does not search our next decision at all. N70's ~4,300 used nodes at cap
  6000 is a whole-game mean; late positions are small.
- Hence widening at ply 4 rarely fires at 1496-6000 here (0-0.25 passes); the shortlist buys ~0.7 ply.
  The binding constraint in the opening is depth to our next turn, not width there.

Open before more build (needs trunk go): measure completed depth and waste by game phase on real j1 positions
(CPU job, trunk's lock); decide whether stage 2 should also narrow opponent/partner width or deepen first.

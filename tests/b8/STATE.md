# B8 state (fork f5ce4f, owner of this worktree)

- Done: census tool (`census.cpp`, `census.py`) builds; it counts every JGS control event (skips k2, retirements k3/k4 by cause, ends k5) with aggregate features only.
- Next: run `python D:/junqi-lab/tools/cpu_lock.py -- python -I -B tests/b8/census.py` (single thread, ~1-2 min) AFTER `python tools/runq.py status` in D:/junqi-lab shows `s2zero: 4/4 done` (CPU order set by trunk: C0, S2, then B8). Tell trunk before running.
- Output: `build/b8/census.json` (counts only). Then write the evidence table + proposed rule rows (pending) for trunk; no change to rule configs or core.
- After B8: B7-0 (particle posterior, opponent's real policy as likelihood) in its own worktree; trunk requirements in its 2026-12-16 message: fresh split-1 deals, full-move and decision-weighted loss, HV1 anchor, deviation in queue question, explicit power.source; plus three ceilings (HV3 / neighbours / human dev) and a readability measurement.
- B7-0 must include positive controls (trunk rule P30): a known-maximum arm (truth-label likelihood, diagnostic only) and a known-worse arm (deliberately wrong likelihood temperature). Without them a negative result cannot close the direction.
- CPU order (trunk, later message): C0 tail, c0p (~3 min), M1 (~20 min), s2zero, then B8. The candidate-first freeze is in force: no new process or tool items.
- User rulings received in this session go to trunk in the same turn.

## Census run (trunk d11826, 2026-12-17, after s2zero 4/4; fork f5ce4f not running)
- `build/b8/census.json`: 3,873 JGS trajectories, 3,871 with an end event. Counts only (no identifiers).
- Control events by kind/cause: skips k2 c1 1,181 / c2 426 / c3 212 / c4 124; retirements k3 c1 2,815 / c2 995 / c3 46 /
  c4 4,452 / c6 66; k4 c0 1,371; ends k5 c1 4 / c2 217 / c4 3,620 / c6 7 / c7 7 / c8 16.
- End shape: c4 (3,620) always follows a retirement with one team at 0 seats (1v0 797, 2v0 2,823) -> elimination win;
  c2 (217) mostly after a move with both teams alive (1v1 99, 2v1 95, 2v2 23) -> candidate draw rule (cf. the earlier
  "draw mismatch 99"); c8 (16) after a retirement, team at 0; c1/c6/c7 rare (4/7/7).
- Semantics of the cause bytes are HYPOTHESES (pending): verify against finished QQ replays (allowed for rule verification,
  red line 1) before any DIFFS row or rule change; rule changes need the user's ruling.
- Next (whoever owns B8): map each cause byte with 2-3 replays per code, then the evidence table + pending rule rows.

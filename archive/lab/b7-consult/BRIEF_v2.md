# Codex 6-hour run b7: beat the four-dark champion HV3 (controller d11826, 2026-12-16)

The user explicitly authorised this 6-hour Codex run (overrides P63 and P20 for this run). Read AGENTS.md, ops/PRACTICES.md
and tests/hv3/NOTES.md first. Work only in `D:/junqi-lab-b7` on branch `codex/b7-belief`; never merge to main, never touch
other worktrees, never push. `data/` in the worktree is a junction to `D:/junqi-lab/data` (read-only, except new game
directories you create under `data/derived/hv2/`).

## Goal (the only thing that counts)
A four-dark player that scores >= 0.53 against frozen HV3 on fresh deals (promotion line, +3 points); aim for 0.58.
Verdicts, offline losses and tools are not progress; a screened candidate is. You own the design: model class, features or
raw sequences, data volume, training, how the belief is used in search. Pick what you judge has the best chance of reaching
the goal in 6 hours, and change course when your own evidence says so.

## What we know (sources in docs/decisions.md, tests/hv3/NOTES.md, ops/ladder.jsonl)
- Only two levers were ever adopted: search architecture (now saturated by compute) and learned belief (HV3: a LightGBM
  residual over HV1's root posterior + per-seat Sinkhorn, root only, +52.5 Elo; dev log-loss 1.658 -> 1.607).
- Belief headroom is large (truth in diagnosis only): exact identities of moved enemy pieces 69.5% vs HV1, all enemy pieces
  95.3%; truth to the mover's team from mid-game +0.33 per case (C0 positive control). HV3 captured +7.5 points of it.
- Conversion: +0.7 to +1.0 point per 0.01 nat of dev log-loss. M1 (2026-12-16, 450 fresh pairs) re-measured HV3 vs HV1
  at 0.549 +- 0.015 (promotion said 0.575 on 120 pairs), i.e. 0.051-0.072 nat bought ~+4.9 points. So the promotion
  line needs roughly 0.03-0.045 nat over b3-1; plan for the upper end.
- HV3's hand-feature GBDT is saturated (500 -> 1,198 games: 0.009 nat; fitted limit ~0.069 over HV1). c6h's three-seat joint
  GBDT: ~0.019 nat, screened 0.4875 on 200 pairs (accuracy up but confident errors 85 -> 92). A new model class is needed.
- Closed or capped (do not reopen without new evidence): coaching intents (C0: -0.022), hand rules and info terms, reply
  prediction (D15/D16), more nodes in hidden modes (D25), leaf value nets (OL1).

## Hard constraints (non-negotiable)
- Red line 5: the player sees only its own Observation/History; truth only as a training label or in a marked diagnosis.
  Before any screen, the isolation test: same observation history, config, seed and node budget with only the truth
  changed must give identical output.
- Evaluation: fresh deals never used for selection (screen: split 1 from 7000 up; check build/ and docs/ that they are
  unused). Dev/selection: `h6` (split 1, 4400-4799, 400 HV3 games). Fixed sample sizes registered before running; never add
  samples after seeing a result. Equal nodes, teams swapped, ms per move reported; time ratio <= 1.2 vs HV3 (user rule).
  Screen protocol: 3 waves of 150/300/450 pairs with O'Brien-Fleming bounds (one-sided alpha 0.05, z ~ 2.91/2.06/1.68),
  non-binding futility (150 pairs < 0.50, 300 pairs < 0.515). Promotion is the user's decision; you report.
- Training data: B0 bank `data/derived/hv2/j0` (HV3 self-play, split 0, 9400-10999). You may extend it to the 5,000 cap with
  the panel's generator (`tools/datapanel.py`: c6_dev_play.exe ... j0 <begin> <end> 32 train-joint). Raising the cap or other
  generators (mixed pools, exploration) is allowed if your learning curve justifies it: write the evidence in the ledger.
- Compute: heavy jobs as runq queues in `D:/junqi-lab/build/queues/b7-*.json` through the CPU lock, each <= 60 min with a
  question, a decides map and power with `expected` and its source. The controller's S2 queues may hold the lock in your
  first hour. torch is CPU-only (2.4.1+cpu); 32 threads.
- Before each costly step, write its expected effect (with source) and the effect it needs; do not screen a candidate whose
  expected effect is below what the screen can detect (c6h lesson: 0.019 nat on 200 pairs had ~15% power).
- Ledger `D:/junqi-lab/build/b7/ledger.jsonl`: one line per run (hypothesis, expected effect, metric, value, SE, minutes,
  verdict, next step). Stage named paths only; never `git add -A`; `pwsh tools/check.ps1` under pwsh; kill by PID with /T.

## Deliverables (last 30 min: no new heavy runs)
`docs/REPORTS/b7.md` in format R: what you built and why, learning curve, offline numbers vs b3-1, isolation result, screen
result with timing, what you closed and why, resume commands, and a ladder row (gain in Elo, lever) for each candidate
screened. Commit named paths on `codex/b7-belief`; leave build outputs in place.

## Not in scope
Edits to main or `D:/junqi-lab` sources, cloud, human game records, promotion, B7-0 particle posterior (fork f5ce4f owns it;
you may use the idea, not its worktree).

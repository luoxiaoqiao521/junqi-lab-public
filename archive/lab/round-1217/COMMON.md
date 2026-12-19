# Round 2026-12-17: common rules for the controller's sub-agents (controller d11826)

You are a Claude sub-agent of the controller. No Codex. Read AGENTS.md (red lines), ops/PRACTICES.md and this file.

## Champions and goal
- Four-dark champion HV5 = B7 relational root belief a01vote + HV2 flag-risk leaf term (v1-1-gbdt, k_centi 3022) with
  search cap 1496. Frozen: tests/b7/final.json; player code tests/b7/fie (arena.cpp, native_model.h, ...).
- Double-open champion HV6 = HV1 + b3-0 root belief + HV2 term (v1-0-gbdt, k_centi 1995), OPT_CAP 1250. Frozen:
  archive/lab/hv6/final.json; binary data/derived/hv2/m1a.exe (env HV3_MODEL=data/derived/hv3/b3-0.bin, OPT_CAP=1250).
- Goal >= 0.58 vs the champion; promotion line 0.53 (the user decides promotion; you only report).

## Measured facts to plan with
- Conversion over the current belief: ~+0.37 point per 0.01 nat (one point). Belief alone gave +15 Elo; belief + HV2
  term was additive in both modes. Learning curve +0.007 nat per 1.6x data. Cutting cap cost nothing in hidden modes.
- HV1 search: root shortlist 18, width 2 replies, nominal depth 8, the profile `cap` binds (~1,500-1,900 nodes/move);
  the 65,536 node budget never binds (NODE_SCALE is a no-op; use OPT_CAP / options).

## Hard rules
- Worktree: you work in your own git worktree on branch `claude/<your-id>`; never commit to main, never touch other
  worktrees. Create a junction `data` -> D:\junqi-lab\data (cmd /c mklink /J data D:\junqi-lab\data) if needed.
  Outputs go to D:/junqi-lab/build/<your-id>/.
- CPU: one 32-thread machine shared with other agents. Every job longer than ~1 minute or using > 4 threads goes through
  `python D:/junqi-lab/tools/cpu_lock.py -- <absolute exe> ...` or a runq queue (`python D:/junqi-lab/tools/runq.py run
  --detach <queue>`; budget <= 60 min; question, decides, power with `expected` and its source). Absolute paths.
  Spawn children with CREATE_NO_WINDOW; never kill by image name.
- Deals: take ranges only from your allocation in ops/deals.json; fixed sample sizes registered before running; never
  add samples after seeing a result. Screens: 3 waves 150/300/450 pairs, O'Brien-Fleming one-sided alpha 0.05
  (z 2.91/2.06/1.68), futility 150 pairs < 0.50, 300 pairs < 0.515. A passing screen goes to its split-2 confirmation
  (450 pairs fixed) and a 150-pair anchor vs the previous champion (anchor pool in ops/deals.json).
- Manipulation check (new gate, from tonight's defects): before any result counts, show that each intervention changed
  the quantity it targets (e.g. nodes/move after a cap change, sampled-ply distribution, model actually loaded,
  term activation / move-change rate >= 5% vs the champion).
- Time: report ms/move and nodes/move for both sides from the same locked games; ratio <= 1.20 vs the champion.
- Isolation: the player sees only its own Observation; truth only as a training label or a marked diagnosis; run the
  isolation check (truth swaps give identical output) on every new player before any screen.
- Expected effect with source written before every costly step; do not screen below what 450 pairs can detect (~+3 pts).
- Commits: named paths only, never `git add -A`; no pushes; human game records never leave the machine.
- Stop and report (do not improvise around) if a premise in your brief is false or a red line is touched.

## Report back (final message, <= 300 words)
What you built, every gate with numbers, screens (score +- SE, pairs, deals, time ratio), the branch and commits,
deal ranges used, and what you recommend next. Append nothing to main yourself.

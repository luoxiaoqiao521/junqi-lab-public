# Direction proposal: build on DeepJunqi (2026-12-19, drafted by session junqi-lab-b9 for trunk review)

Status: the user agreed in principle and asked the trunk to review and complete this. Nothing below has been executed except where marked "done".

## Why
- The external yardstick showed our ladder was closed. HV11 scores 0.020 vs the DeepJunqi (DJ) policy gen18118 (P0b), despite about 1,900 internal Elo of gains measured against our own lineage, layouts and referee.
- P3B-0C from scratch works but is far behind DJ. Results:
  - imitation cold start: 0.41 vs DJ strong;
  - PPO segment 3 (about 10k self-play games) vs HV11 over 450 library pairs: clean 0.606 ± 0.018 (776 games); conservative 0.536 (D08 games counted as HV11 wins); draws 38%;
  - DJ policy vs HV11: about 0.98.
  Reaching DJ's level locally needs about 1M games (10–40 GPU-days).
- Our unique assets are the margin over DJ: QQ rule verification, human games and layouts, search and belief work, and the practice-advice goal.

## Proposed direction
1. DJ policy (and DJ search) becomes the standard opponent and the starting point. Every gate reports the score vs DJ as the headline; internal Elo is secondary.
2. Next: rule checks against human replays (human-game stage B). The D08 fix (rule v3, merged 914ebc29) gives 0/200 lockstep differences vs DJ. Still open: pending rules, draw rules (quiet limit 71, ply cap) and flag/skip rules. After that, pick one rule core for training and for the arena.
3. Our search and belief work builds on DJ: DJ search, our belief work (B7/B9 findings) and layout robustness (human layout library), measured vs DJ policy and DJ search.
4. The from-scratch P3B line continues at low priority on idle GPU time, as the license-clean fallback (the only line open to commercial use).

## License (user question 2026-12-19; recommendation given, trunk to record)
- Code: DJ is Apache-2.0, so our code plus modified DJ code may be published (keep DJ's LICENSE, mark changes).
- DJ weights, and anything derived from them (fine-tunes, distillations; to be safe, also nets trained against DJ outputs), are CC BY-NC-SA 4.0. If published, use the same license with attribution, non-commercial, share-alike. Recommended: publish code plus a download script; any derived weights go out separately, labelled CC BY-NC-SA 4.0.
- Tag every checkpoint "DJ-derived" or "clean". publish_check should refuse DJ-derived files under any other license. Red line 8 is unchanged (human games stay local).

## Open issues found in the review (not yet addressed)
- Isolation: the DJ observation shows only the mover's own pieces at game start (checked). The swap-truth test (same public history, different hidden truth gives the same output) on the DJ observation path and our net is still owed. DJ's `--opponent-oracle` must stay off.
- Training/evaluation layout mismatch: P3B trains on DJ random layouts but is evaluated on library deals. Human layouts are untested.
- Draw rate 38% vs HV11; the draw penalty is arbitrary.
- Measurement: D08 exclusions (about 12%) bias the P3B vs HV11 confirmation; future matches should use v3 (JUNQI_RULE_FILE).
- Promotion decision for PPO seg3: the clean score passes 0.58, the conservative bound does not, and the human-layout arm has not run. Trunk to decide; in light of DJ it is an intermediate step in any case.

## In flight at handover (session junqi-lab-b9)
- PPO chain build/gpu/p3b/ppo2.cmd (segments 4–6 until about 04:35Z; per-segment evals vs strong in build/gpu/p3b/eval-ppo2-seg*.log).
- Confirmation wave 2 build/queues/p3b-conf-2.json (almost done; results in build/p3b/hv/conf-61225..61435.jsonl).
- State: tests/p3b/STATE.md. HV11 data generation stopped per PLAN_P3B (decisions 2026-12-19 03:20Z).

## Trunk review and decisions (junqi-lab-83, 2026-12-19 ~03:45Z, inside the user's window: proceed as recommended)

Adopted: points 1-4 and the license split, with these additions.

1. **Promotion done: HV12 = P3B PPO seg3** (archive/lab/hv12/final.json, ladder row; license tag "clean").
   - 450 pairs split 1 61000-61449: 0.605 ± 0.013 (797 clean games, z 7.9).
   - Conservative 0.536, counting all 103 D08-diverged games as HV12 losses; still ≥ 0.53.
   - Time ratio 0.17.
   - The owed swap-truth isolation test was run first: tests/p3b/iso_swap.py, 13 hidden-identity swaps, 1,179 comparisons by opponents and the partner, 0 differences. The negative control (the swapped seat itself) differs 141/141, so the test has power.
   - Caveat: library-deal protocol for both sides (HV11's own protocol is chooser layouts). Human layouts untested.
2. **Headline metric = score vs DeepJunqi gen18118 (greedy), then vs DJ plus search** once measured. HV12 vs DJ policy is running now (100 pairs, DJ referee = our v3, so no exclusions; build/p3b/hv12dj-*.log). Every gate reports it first.
3. **Rules:** v3 becomes the default at this champion change.
   - The DJ referee (= v3) already governs HV12 training and DJ-engine evals.
   - tests/do1/plan.json still names v2 and is pinned in the old champions' inputs, so the switch is done as a ticketed change with re-pins.
   - Until then, bridge matches run under v3 via JUNQI_RULE_FILE.
   - Stage B (human replays) checks v3 and the other pending rules next.
4. **Order of work:**
   1. HV12 vs DJ headline (running).
   2. Human-game stage B: rule check plus human layout library. This also fixes the train/eval layout mismatch: train on human layouts plus random, evaluate on library plus human held-out.
   3. Measure DJ search vs DJ greedy, to set the target and price the search lever.
   4. Then search and belief built on the strongest available policy.
   5. P3B from scratch continues on idle GPU as the clean line, with draws handled by the draw penalty re-tuned against a fixed opponent mix (38% draws is too high).
5. **Licensing implementation (todo, small):**
   - ops/checkpoints.json registry: path, sha256, tag clean | DJ-derived, provenance.
   - tools/publish_check.py refuses any DJ-derived file or anything under build/quarantine/ unless it is shipped with the CC BY-NC-SA 4.0 notice.
   - The DJ source tree stays outside the repo until a ticketed import that keeps their LICENSE.
6. **Old lines:** the HV-lineage items (RV1′, N6, IP1, N7′, R10) are paused. Their findings carry over: belief does not scale with more games from the same layout pool; layout-family diversity does, and models are selected on held-out families (tests/b9/STATE.md replicated table: base +0.026, +lc1-a +0.041 at about 1.6 SE, +lc1-b nothing; the earlier "doubles" was single-seed noise and is retracted). The optimizer's curse finding also carries over to the DJ-based search/belief work.

## User ruling 2026-12-19 ~04:10Z: rules = DeepJunqi four-dark-v1

- "Just align with DeepJunqi's rules; they are the same set." The DJ referee (= our v3) is the single rule core for the arena and training. Our referee stays aligned via lockstep with 0 differences as the gate, on random and strong-play games.
- Already aligned: no-move elimination (v3), the 71 quiet-move draw with collision reset, skips and resignations not counted (no skips in our play), marshal-death flag reveal, bomb on flag (both removed, flag captured).
- Our 3,000-ply truncation is a simulator guard only.
- The QQ rule-check part of stage B drops to a cheap sanity check (the D08 QQ evidence is recorded). Stage B keeps the human layout library.
- tests/do1/plan.json switches to v3 with a ticketed re-pin.

## Review additions (trunk junqi-lab-83, 2026-12-19 ~04:30Z): omissions, DJ upgrade points, order

### Measurement
- Headline **panel**, not a single number: DJ greedy, DJ + search, DJ heuristics (strong, railguard), HV11 and HV12, the EXT1a exploiters E4 (marshal-holder) and E5 (bomb-bait), and later humans.
- Promotion keeps the sequential screen (150/300/450, OBF) plus a 450-pair confirmation. Screens report wave scores, never 20-pair picks: seg5 picked at 0.60 on 20 pairs screened at 0.508.
- A learning-curve plot of score vs self-play games is kept per route, to forecast each route's ceiling.

### Champion base
- **HV13 = DJ gen18118 greedy, tagged DJ-derived (non-commercial, approved by the user).**
  - Isolation swap test on the DJ path: 0/1080 differences.
  - Evidence so far: HV12 scores 0.072 vs DJ (200 games).
  - The 450-pair confirmation vs HV12 is running (seeds 8000-8449).
- From then on, every candidate is measured against this champion first.

### Upgrade levers over DJ, ranked by value per hour
1. **Search pricing.** DJ search vs DJ greedy is running. DJ's own docs show several search knobs with no measured gain, and small evaluations. Our harness (screens, OBF, 450-pair confirmations) plus OC1 root shrinkage and belief-weighted worlds are the edge.
2. **Exploiter stress test (cheap).** E4 and E5 vs DJ through the bridge (v3 referee). This exposes DJ weaknesses for targeted fixes.
3. **DJ warm-start PPO arm (DJ-derived).**
   - Fine-tune DJ with: an opponent pool (past checkpoints + DJ), an EMA checkpoint, GAE instead of terminal-only Monte Carlo, the draw penalty tuned by the running sweep, and human plus random layouts.
   - Gate: ≥ 0.53 vs HV13 over 450 pairs.
4. **Network inputs.** Per-piece route and repeat counts, contact edges (B7 event tape), history beyond 64 plies. Selected on held-out layout families.
5. **Belief-weighted search.** DJ belief plus our calibration and held-out selection. Belief scales with layout-family diversity, not more same-pool games.
6. **Layouts.** Stage B human layout library; a learned setup policy (historically about +200 Elo for us; DJ has a setup net); training layouts = human plus random; promotion reported on library and human held-out.

### Clean line (P3B, low priority, idle GPU)
- Plateaued at about HV12 since seg3; seg5 screen futile.
- Next for it: opponent pool + EMA + GAE before any more segments.
- It cannot approach DJ without about 100x the games, so it stays the license-clean fallback only.

### Still undefined
- The practice-advice metric for humans (final goal). To be drafted after the human layout library: top-3 agreement plus counterfactual win change on held-out human games.

## Execution order after the user's review (2026-12-19 ~07:00Z)
User decisions: the fork lives in a separate repo (done: D:/junqi-dj, branch lab, upstream 83a95b7); no reinventing;
use the local RX 7800 XT instead of cloud where possible; leave an interface for real human opponents or a platform
connector (done: lab/seats.py ExternalSeat and ReplaySeat, lab/match.py, lab/records.py); later, a gap analysis of
why a month of our work fell short of DeepJunqi; then execute in order.
- S0 fork: done; native module built; a DJ-vs-DJ game plus record round-trip passes.
- S1 search speed on the 7800 XT. DirectML needs several patches (inference_mode, one_hot, dtypes, linear), so
  official AMD ROCm PyTorch for gfx1101 is being installed in a separate venv (build/venv-rocm, pip from
  stable.repo.amd.com; OS is Windows 10, while AMD lists Windows 11, so WSL2 is the fallback). Gate: DJ search
  ≤ 1 s/move locally; else cloud (budget pending).
- S2 local QQ adapter (QQ archive to DJ judge records, allow_pass and resign mapping), a held-out human layout
  library, and an advice benchmark.
- S3 gate layer on DJ arena/adaptive_eval: fixed panel, OBF dev set, a locked 450-pair confirmation set, no
  auto-promotion.
- S4 price and improve DJ search plus belief v4 (locally if S1 passes).
- S5 workbench (DJ utils/web.py) with the external-seat hook and local inference speedups.
- Later: the gap analysis ("why our month fell short of DeepJunqi"), written as a report.
- S1 result (2026-12-19 ~07:40Z):
  - build/venv-rocm: AMD official torch 2.15.0+rocm10.2.0 for gfx1101 from stable.repo.amd.com/rocm/whl-next. It
    works on this Windows 10 machine (HIP 7.17, RX 7800 XT visible).
  - But it is slow: DJ search 3.6-5.5 s/move (rule-sampled worlds 3.6-4.5, belief v4 4.5-5.6; bf16 slower at
    6-10), against 6.8 on CPU. The policy forward at batch 256 runs at 150 positions/s, and fp32 GEMM reaches
    1.8 TFLOPS (DirectML 8.8).
  - DirectML needs patches to DJ code (inference_mode, one_hot, dtypes, then a linear-layer dtype error).
  - Gate (≤ 1 s/move locally): not met. Options:
    - WSL2 ROCm (Linux stack, needs installs inside the WSL distro);
    - finish the DirectML patches (P3B's shims cover the policy path);
    - the $1-3 cloud check.

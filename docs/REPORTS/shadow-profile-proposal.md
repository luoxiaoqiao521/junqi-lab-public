# Shadow mode and piece profiles: proposal for trunk review (2026-12-20, junqi-lab-1d)

Status: **pending trunk review** (registered as `NEXT-id-probes` in ops/approved.json, due 2026-12-22). The user asked for this to go to the trunk for review, additions and refinement. Champion: HV15 = djt4 checkpoint_0044 (0.591 ± 0.015 over 450 pairs vs HV14).

## 0. Inputs
- User questions (2026-12-20): (Q1) Tesla-style "shadow mode": replay real human games, find where the human's move differs from the model's, work out why, correct the model, without disturbing match training. (Q2) "Piece profiles": a per-piece probability of being each rank, built from how each enemy and partner piece moves; can it help the coming training?
- Gemini (Antigravity, session antigravity-full:71886f62) gave an independent plan without seeing mine. It also said Q2 should be probed first. Code claims checked: `MidgameLibrary`/`replay_start_*` and the `auxiliary` hook exist in D:/junqi-dj/src/junqi/move_train.py (L108, L630, L1305); the policy input already has `piece_support` (networks.py L315).
- Evidence: oracle ceilings for HV14 (gap-s2b): all enemy identities +560 Elo, enemy marshal +199, bombs +192, bombs in plies 0-39 +91, flag +17 (n.s.). The hand-built bomb detector (BD1) got 1.8% of the early-bomb ceiling. The belief-hint arm gap-s2d stands at 0.41 after 28 games (unfinished). A5: search over rule-sampled worlds picked moves worse than the net's own choice (−0.37 ± 0.10 and −0.17 ± 0.08 per changed move).

## 1. The user's challenge, and the corrected position
**Claim in my first summary:** "skip judging whether the human was right; A5 shows that kind of judgement is unreliable."
**User's objection:** is that certain? If the judge is unreliable, studying piece profiles is the same problem.

The user is right, and the claim overstated A5:
- A5 tested one judge: depth-limited search over **uniformly sampled** worlds, i.e. hidden layouts consistent with the rules, weighted by nothing that movement reveals. A5 shows that judge is bad. It does not show judging is impossible.
- A counterfactual judge is only as good as the worlds it samples, and better world sampling *is* a better piece profile. So Q1's judge and Q2's profiles are the same lever, belief quality, and A5's failure is most likely a belief failure.

**Ways to verify a judge (none were tested before claiming):**
1. *Positive control in our own self-play.* We know the true hidden state there. For a position, the true value of moves a and b can be estimated by many stochastic rollouts in the true world, and the observation-consistent value by repeating that over the true worlds of many positions with the same information state. A judge is usable only if its verdict (from sampled worlds) agrees in sign with the true-world estimate well above chance (e.g. ≥ 70% on positions where |ΔQ| > 0.05). The same harness then grades uniform worlds (A5's judge), DJ belief v4 worlds, and a profile-weighted sampler.
2. *Truth-world judge as an upper bound.* On QQ records with complete layouts, play both moves in the true world. This is biased toward lucky moves. It is still useful as the ceiling the belief judge is compared with (gap-s2b/s2d pattern).
3. *Outcome-level check.* Whatever the judge picks must in the end win more games vs the champion (screen 200 pairs, confirm 450). No judge verdict counts as progress by itself.

**Why replay starts do not need a per-position judge.** Self-play started from human positions learns the *information-state* value. The policy sees only its own observation, and the hidden layout comes from a real game, so lucky outcomes average out over many positions. The outcome is an unbiased judge in aggregate, not per position. This is a reason to try replay starts; it is not proof they help, and the A/B decides. The judge (point 1) is still worth building, because it is the same harness that measures piece profiles.

## 2. Why the network does not already combine all the information itself
It can, in principle: the policy sees the last 256 moves plus `piece_support`. Likely reasons it under-uses them, roughly in order of weight:
1. **Training signal, not ability (root cause).** PPO gets one noisy scalar per seat per game: win, draw or loss after ~300 plies among 4 players. "This piece moved like a bomb" helps only if it changed a sampled game's result, so the gradient for reading pieces is tiny and buried in noise. In self-play, the true rank of every hidden piece is known at every ply: dozens of exact labels per position against about one bit per game.
2. **Co-evolving opponents.** Both sides are the same net. Any movement "tell" it learns is also something its opponents learn to stop giving away, so the readable signal keeps moving (towards equilibrium, where only unavoidable information leaks). That limits what any profile can read: BD1 found early bombs mostly unreadable from public play. Part of the +560 ceiling is irreducible.
3. **Small, slow updates.** One GPU, lr/8, 1,536 games per update: the net learns the easiest win-correlated patterns first.
4. **Self-play distribution.** It learns profiles of *its own* style. Against humans (different tells, different layouts) those profiles are miscalibrated; this is where human records add something self-play cannot.

**Why an auxiliary identity loss can hurt tactics.** The identity head and the policy share one trunk of limited capacity. With dozens of identity labels per position against one PPO signal, an unweighted loss lets the identity gradient dominate the shared features. That is a weighting problem, not a reason to avoid it: start with a stop-gradient linear probe (measures, changes nothing), then a small weight (α 0.02–0.1) or gradient-norm balancing, and watch the panel and entropy against stop lines (DJ's own docs, four-dark-alex-jepa.md, warn about forgetting with strong identity gradients).

## 3. Proposed order (user chose "probes, then decide")
1. **P-a, CPU, zero games:** linear probe on HV15 cell features for the hidden rank of enemy and partner pieces, compared with DJ belief v4 on the same positions (cross-entropy per piece; marshal/bomb buckets; plies 0-39 vs later). If HV15 ≈ v4, the information is already in the net and the identity head is unlikely to help; if v4 or the truth ceiling is far ahead, the head has room.
2. **P-b, CPU:** check that the QQ records carry complete starting layouts and clean move sequences (needed for replay starts and for judge point 2). Personal identifiers stay out of context and logs (red line 1).
3. **P-c, optional:** judge-calibration harness (section 1, point 1) on self-play positions, grading uniform vs v4 worlds. This decides whether search/judging (A5 line) is worth reopening with belief worlds.
4. **One candidate, a fork of djt4,** picked by P-a/P-b:
   - training-only per-piece identity head (α 0.05) vs plain djt4, or
   - 15% replay starts from human disagreement positions vs plain djt4.
   Same update count; screen 200 pairs, then confirm 450 vs the champion. Plain djt4 keeps training meanwhile (proven lever: +64 Elo per night).

## 4. Points for the trunk
- Is the judge-calibration harness (P-c) worth its cost now, or only after P-a?
- Gemini's suggested promotion gate for human-data candidates: no regression on random layouts (≥ 0.50) and ≥ 0.53 on held-out human layouts. Adopt, or keep the single random-layout gate?
- The panel opponent should change from HV14 to HV15 at the start of the next djt4 session (kept at HV14 for this session so the curve stays continuous).

## 5. Proven designs from outside (added 2026-12-20 after the user asked for them)
- **Ataraxos** (Sokota, Vinitsky, Hu, Kolter, Farina; arXiv 2511.07312, Nature 2026: superhuman Stratego, 15-1-4 vs Pim Niemeijer, a few thousand dollars of compute). DeepJunqi's move network copies its architecture (D:/junqi-dj/docs/four-dark-titan-ataraxos.md). Ataraxos does piece profiles with a **separate** belief network (57.1M parameters, trained on self-play trajectories of the final policy to maximise the log-likelihood of the hidden pieces). Because that network is separate, the policy's tactics cannot be disturbed. Its test-time search samples worlds **from that belief network** and performs one damped self-play update (gains are bounded: it mimics one update step). Our A5 probe searched over **rule-sampled** worlds; DeepJunqi's search only uses learned belief when `--belief` is passed (four-dark-search.md L7). So A5 tested Ataraxos's search without its key ingredient. DeepJunqi's own search comparisons with belief v3 have confidence intervals that cross zero; search has not been proven on Junqi.
- **Hanabi:** auxiliary prediction of one's own hidden cards helped (SAD), and Learned Belief Search (Hu et al. 2021, a co-author of Ataraxos) showed a cheap separate belief model plus search pays off. Evidence for both designs: a small auxiliary head in a shared network, and a separate belief model.
- **Multi-task weighting** (GradNorm, PCGrad, uncertainty weighting) is the standard fix if an auxiliary head is used.
- **DeepNash / R-NaD** (Stratego 2022): regularisation against drift and cycling. DeepJunqi's magnet KL is the same family, so it is already in use.
- **Human data:** piKL (Diplomacy/Cicero) regularises towards a human-imitation policy. That matters for advising against humans, not for beating the champion; the user already ruled that human records train belief, not policy imitation (2026-12-19).
- **Not suitable:** ReBeL / Student of Games public-belief-state search (the hidden state is far too large in four-dark).

**Revised recommendation (pending trunk review):** follow Ataraxos's order. (1) P-a: also measure DJ belief v4 against the truth on HV15 self-play. (2) P-c: the judge-calibration harness, rule worlds vs belief-v4 worlds. This is the cheap test of whether belief-sampled search is worth reopening. (3) If belief worlds pass the calibration and rule worlds do not, rerun A5 with `--belief` v4 (and later a belief model retrained on HV15 self-play, as Ataraxos trains on the final policy), with the time ratio reported. The auxiliary head inside the policy moves to second choice. The separate belief network gives the same dense supervision without touching tactics, and it is the design that has been shown to work in Stratego.

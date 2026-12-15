# Direction check 3: which architecture can give +8 points (score >= 0.58) over the champion?

You are an independent advisor. Do not modify any file. Do not run network commands. Your own view first,
then the strongest case against it. Challenge the framing if it is wrong.

## Setting
Siguo Junqi 2v2, two hidden modes. Champions: double-open = HV1 (selective expectimax over per-piece rank
marginals, 8 plies, ~2 likely replies per node, forecast cap 2000, hand leaf evaluation); four-dark = HV3
(HV1 + a learned root-belief refinement, held-out +52.5 Elo vs HV1). The user wants each new generation to
aim at >= +8 points (score >= 0.58) against the current champion, not the 3-point adoption floor.
Constraints: players see only their Observation (isolation tests); no strategy fusion (no solving sampled
full layouts as if known); C++ rules core; each run <= 60 min; 6-core CPU now, 16-core next week.

## Everything measured (scores vs the champion of that mode unless noted; 100 games = 50 deals x 2 seatings, se ~4.7)
Headroom (diagnosis, truth only in diagnosis):
- Searcher given all enemy identities: 96% / 95%. Division+ only: 85% / 84%. Moved enemy pieces exact: 75% / 70%.
- Free probes (one random enemy piece revealed per seat every 16 plies): 51% / 59% (noisy).
- Opponent blind to our behaviour (its behaviour-reading refine disabled for our pieces): we score 67% (double-open) / 62% (four-dark).
Beliefs:
- HV3 belief: four-dark dev 61% (200 g), held-out 57.5%; double-open 52%. Ablation (four-dark, same deals): enemy-only 48%, partner-only 50%, full 61%.
- Offline the belief plateaus: more games (2.4x) adds little; within-game rows are correlated (~50 independent labels per game); 4 feature families
  (seat context, start neighbours, move-order timing, cross-seat) give <= -0.012 log-loss; per-move learned evidence adds ~0. Unmoved top pieces stay at prior.
Search:
- Extra compute (forecast cap 4000-8000, depth 10): double-open 55.5-57% at 1.7-3.7x time; four-dark vs HV1 53.5-55%; HV3+compute vs HV3 51.5%.
- Reply-law audit: the opponent's actual next move is in the law's top 2 only 44%, top 1 28%; a learned ranker reaches 47% / 31%.
Failed to confirm on fresh deals (screen -> confirm): leaf info term 55.5 -> 51; root info tie-break 54.5 (random control 52); concealment leaf
penalty 59 -> 49.5; anti-reader root choice 46.5-52.5 (it did lower the reader's P(top) of our top pieces mid-game 0.35 -> 0.29);
reader-informed public rows in search 56.5 -> 49.
Learned flag-risk leaf term (earlier): +16/+17 Elo held out.

## Questions
1. Given this, where can +8 points realistically come from? Rank concrete architectures by expected gain per
   week of work on a 16-core CPU. Consider: search that models the opponent's beliefs and future mistakes
   (opponent-model search / theory of mind), sampling-based imperfect-information search that avoids strategy
   fusion (e.g. information-set MCTS with belief-consistent determinisation at chance nodes only), learned
   value or policy networks from self-play (on CPU), endgame solvers, opening play, opponent exploitation of
   HV1 habits, ensembles. Add your own.
2. What does the pattern "every screen at 55-59% fails to confirm" say about our process, and what should change?
3. The concealment ceiling (62-67%) is large but three mechanisms failed. Is there a mechanism you'd bet on?
4. Is there a likely bug or blind spot in the table (e.g. the double-open late-game belief ranks a mine above
   the true unmoved marshal in 100% of 146 late samples, while four-dark ranks the marshal first)?

## Answer format
1. Ranked recommendations with expected gain and the evidence each rests on.
2. Strongest argument against your top pick.
3. First 60-minute experiment and what result would change your mind.
4. Blind spots.

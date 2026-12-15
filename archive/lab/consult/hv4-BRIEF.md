# Direction check 2: the controls you proposed are in. What now?

You are an independent advisor. Do not modify any file. Do not run network commands. Give your own
view first, then the strongest case against it. Challenge the framing if it is wrong.

Context is the same as your last answer (Siguo Junqi 2v2, HV1 champion = selective expectimax-style
search over per-piece rank marginals; double-open sees partner, four-dark sees only own pieces).
You recommended: controls for prophet knowledge and confident errors, an offline belief probe, then a
root-only joint belief model, then information-seeking play.

## Results (score of an injected-truth HV1 against plain HV1, 32 development deals x 2 seatings)

| Mode | Truth given to the searcher | Score |
|---|---|---|
| double-open | all enemy identities | 96.1% |
| double-open | enemy division+ only (others "not top") | 85.2% |
| double-open | exact identity of every enemy piece that has moved so far (unmoved: HV1 belief rebalanced to remaining counts) | 75.0% |
| double-open | exact identity only of moved enemy pieces that are division+ | 61.7% |
| double-open | division+ as row 2, but 20% of top pieces persistently swapped with a mid-rank piece (confident error) | 75.8% |
| four-dark | enemy identities | 95.3% |
| four-dark | enemy division+ only | 83.6% |
| four-dark | moved enemy pieces exact | 69.5% |
| four-dark | moved enemy division+ exact | 67.2% |
| four-dark | division+ with 20% confident swaps | 79.7% |

Node counts per move are similar for both sides in all rows (no search-size artifact).

HV1 belief on held-out games, probability on the true rank of enemy division+ pieces:
unmoved 0.09 (double-open) / 0.09 (four-dark); moved 1-3 times 0.44 / 0.36; moved 4+ times 0.68 / 0.54.
86% (double-open) and 58% (four-dark) of enemy hidden piece-observations are of unmoved pieces.

Offline probe: LightGBM multiclass residual stacked on HV1's posterior (init score = log HV1 row),
with HV1's trace features per rank (choice likelihoods under HV1's reply law, omissions, regret,
combat support), geometry, and seat-relative ranks (percentile of moves/attacks/top-mass in seat),
then per-seat Sinkhorn to HV1's expected counts. Trained on 500 HV1 self-play games per mode (fit
split), tested on 200 new games per mode on development-split deals (disjoint layout families):
- double-open: overall log-loss 1.596 -> 1.575; division+ p_true early 0.191 -> 0.200, mid 0.422 -> 0.433.
- four-dark: overall 1.658 -> 1.607; enemy division+ mid 0.312 -> 0.343; partner division+ mid 0.219 -> 0.267.
- Confident-wrong rate (max prob > 0.8 and wrong) rises in late game for division+ (0.03 -> 0.14 double-open).
Match screen of this root belief vs HV1: four-dark 60.9% (64 games, equal time per move 107 vs 107 ms), double-open 52.3% (64 games). A 100-deal confirmation on fresh development deals is running.

Started next: an information term at search leaves (code in `code/info_term.h`): credit entropy removed
from enemy rows since the root (weighted by root division+ mass), charge entropy removed from public
rows of our own top pieces; only rows whose support changed count; kappa in units of a platoon's
value per nat, screened at 0.5 and 1.5. Results: kappa 0.5: 48.4% in both modes (64 games each); kappa 1.5 running.

## My reading (attack it)
1. Passive inference is close to saturated for this opponent family: a strong stacked model barely
   moves top-piece accuracy, and even perfect knowledge of everything that has moved is worth
   ~70-75%, while most oracle headroom is about unmoved pieces.
2. Unmoved-piece identity can only come from (a) probing/trading, (b) deduction by elimination once
   others are known, (c) better layout priors (joint/conditional), (d) omission evidence (already in).
3. So the next architecture should make information acquisition and concealment explicit in search,
   not improve marginals. The leaf entropy term is a crude first version.

## Questions
1. Is reading 1 sound, or is the probe too weak to conclude (features, model class, data size,
   training on in-sample prior layouts)? What decisive check would you run?
2. For information acquisition in an expectimax-over-marginals search with an 8-ply horizon, what is
   the principled design? Options: leaf entropy credit (done), value-of-information estimated from
   the oracle dose curve, a root-level probe planner (choose a probe target and commit for several
   moves), search over belief-state value V(b) learned from self-play, explicit "scout" macro-actions.
   Which is most likely to produce a generational gain, and how to avoid the HV2 trap (leaf terms that
   predict well offline but do not move Elo)?
3. Concealment: our top pieces are read by the opponent at roughly the rates above. What is the best
   cheap measurement of concealment value before building anything?
4. Anything else in the table that you find surprising or that suggests a bug?

## Answer format
1. Verdict on reading 1 with the decisive check.
2. Recommended design for information/concealment, concrete enough to implement in a day.
3. The next 60-minute experiment and the result that would change your mind.
4. Blind spots.

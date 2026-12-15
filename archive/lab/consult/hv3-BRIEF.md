# Direction check: what should the next Siguo Junqi hidden-mode architecture be?

You are an independent advisor. Do not modify any file. Do not run network commands. Your own view
first, then the strongest case against it. Challenge the framing if it is wrong.

## Context
Four-player 2v2 Siguo Junqi. Double-open: a player sees own and partner pieces. Four-dark: own only.
Champion: HV1 = likely-reply selective search (8 plies along ~2 replies per node, ~65k node cap,
~100-125 ms/move) over a belief Position: per-piece rank marginals built from an opening prior,
public constraint propagation, and a LightGBM residual that reads each piece's movement behaviour.
Leaf evaluation is hand-written (material, flag pressure). Code for HV1's search is in `code/`.

History: every big gain came from a new architecture (HV1 beat the previous champions by +338/+368
Elo). HV2 generation 1 added a learned flag-risk term to HV1's leaf evaluation (observation-only
features, trained on 1,000 HV1 self-play games): offline it predicted flag loss well, but held-out
against HV1 it gained only +16/+17 Elo (sequential test 0/+60 accepted H0 in both modes), at ~1.55x
time. A stronger weight played worse.

## New measurements (32 development deals per row unless noted; diagnosis only, truth injected
into HV1's root belief, same search; score of that player against plain HV1)

| Mode | Truth given to the searcher | Score |
|---|---|---|
| double-open | all hidden identities | 96.1% |
| double-open | enemy division, corps, marshal locations only (and "not top" for the rest) | 85.2% |
| double-open | enemy flag location only | 42.2% |
| four-dark | all hidden identities (enemy + partner) | 98.4% |
| four-dark | enemy identities only | 95.3% |
| four-dark | partner identities only | 56.3% |
| four-dark | enemy flag location only | 44.5% |
| four-dark | enemy division, corps, marshal locations only | 83.6% |

Dose-response (double-open, every enemy piece's belief replaced by alpha*truth + (1-alpha)*HV1 belief,
which stays inventory-consistent): alpha 0.25 -> 74.2%, alpha 0.5 -> 91.4%, alpha 1 -> 96.1%.
Caveat: a uniform blend toward truth is not what a better model produces (a model improves some pieces
much more than others and can be confidently wrong).

Partial reveals of mines/bombs crashed: zeroing ranks in single-piece marginals broke the per-seat
inventory consistency that settlement enforces (independent marginals, no joint model).

HV1 belief accuracy on its own self-play (probability on the true rank, early / mid game):
enemy flag 0.79 / 0.97; mines+bombs 0.34 / 0.56; engineers 0.28 / 0.46; platoon-battalion 0.18 /
0.28; regiment-brigade 0.10 / 0.17; division+ 0.18 / 0.40. Partner pieces in four-dark are as poorly
known as enemy pieces (division+ 0.14 / 0.21). Top-1 accuracy for division+ early: 17-19%.

Flag-loss autopsy (1,000 HV1 self-play games): only 7-9% of flag losses were preventable at the
losing side's last decision; most were decided 2-4 own decisions earlier.

Iteration cost today: ~0.6 self-play games/s on a 6-core machine; a held-out test is 15-25 min;
each architecture round has taken hours, mostly in building and gating.

## Hard constraints
- Players see only their own Observation; isolation tests must pass. Truth only for training labels
  from finished games and diagnosis.
- No strategy fusion: do not solve sampled full layouts as if known (rules out naive determinized
  search / PIMC per world). Keep leaf evaluation and capture extension in search-based players.
- One C++ rules core. Runs under 60 minutes each. Cloud compute is allowed for code and self-play
  data only (needs the user's go-ahead for cost).

## Questions
1. Given the table, what architecture would you build next, concretely? Options we see (add your own):
   A. A learned joint belief model (sequence/graph network over the observation history) with
      inventory-consistent output (e.g. per-seat assignment via Sinkhorn/IPF), plugged into HV1 search.
   B. Information-seeking play: make the value of locating enemy top pieces explicit in search
      (probing, trading, scouting with cheap pieces), since locating them is worth ~+300 Elo.
   C. Concealment: our own leakage of top-piece locations to opponents (never measured).
   D. End-to-end learned policy over observations (DeepNash-style regularised self-play), no beliefs.
   E. Keep HV1 and retrain its residual belief model on more on-policy data (incremental).
2. Is "beliefs about the enemy's top pieces" the right target, or is the table misleading
   (e.g. the oracle also changes search speed and pruning)? What control would you add?
3. Which offline metric should gate iterations so a round takes minutes, not hours?
4. What blind spots do you see that the measurements above do not cover?

## Answer format
1. Recommendation and the evidence it rests on.
2. Strongest argument against it and best alternative.
3. The first 60-minute experiment you would run and what result would change your mind.
4. Blind spots.

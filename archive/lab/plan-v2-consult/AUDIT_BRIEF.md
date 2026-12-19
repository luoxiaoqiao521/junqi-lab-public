# Decision consultation: plan v2 for making the trainer iterate (board-game AI research)

You are an independent advisor. Do not modify any file. Do not run network commands.
Context: four-player, two-team hidden-information board game. The champions are search players: HV3 (four-dark mode,
everything hidden but your own pieces) and HV1 (double-open, allies visible). The goal is >= 0.58 score vs the current
champion in each mode; the promotion line is >= 0.53. Second goal: practice advice for human players (no metric yet).

## Evidence (in this directory)
- LADDER.jsonl: every candidate-vs-champion comparison so far, with its lever and whether it was adopted.
- PLAN.md: the controller's plan v2 (Chinese). Section 0 is the retrospective, section 2 ranks levers, 2b lists near-miss
  candidates from existing parts, 3 is the generation loop, 4 is quotas, 7 is risks.
- PRACTICES.md: the register of practices (P) and research directions (D) with measured ceilings and closures.

Key numbers not in the files: one continuation where a single move is changed flips the game result 1/4-1/3 of the time
(chaos); 400 games give a standard error of about 2.4 points; +3 points needs about 900 games to detect; the belief
conversion is about +1 point per 0.01 nat of identity log-loss (from HV3: 0.072 nat bought +7.5 points); HV3's belief
features have a fitted learning-curve ceiling of about 0.069 nat; a learned joint team-belief prototype gained only
0.019 nat and scored 0.4875 (200 pairs); 4 truth-revealing oracle probes show the value of hidden information builds up move by move.

## Disputed points (give your own view on each; the controller has no settled view)
1. Order of the next candidates: S2 (double-open, stack existing parts, expected about +30 Elo if additive), B5 layouts
   (four-dark effect unknown; zero-game conversion check first), S1+S3 (HV2 flag-risk term retrained on new champion
   games), B7 (new belief model class trained on a 20,000-game self-play bank), or a new search-structure lever (for
   example belief updates inside the search, headroom never measured). What order maximises expected adopted gain per
   hour, and why?
2. The coaching layer (C0 probe running: four hand-designed intents vs four noise "null intents"): if it shows
   headroom, should the follow-up be a learned selector over hand intents, or should intents be dropped in favour of
   learned parameters directly? The ladder says hand-designed rules never paid.
3. Loop design: data from champion self-play only, or a population (older champions, anchors, exploiters) to avoid a
   narrow distribution? How should gates handle seed instability: ensembles, a fixed number of epochs?
4. Is "at most about 1/5 of the hours on overhead, and a stall forces a candidate" the right quota, or does it starve
   necessary infrastructure?
5. Metric for the second goal (advice to humans), using about 600 strictly replayed local human games (aggregates only).
6. Any blind spot the plan still has.

## Constraints
Truth only as training labels or marked diagnoses; private data stays local; each run <= 60 minutes with a verdict;
pre-registered queues with power from the expected effect; record failed gates and advance when the overall evidence is
positive (user rule).

## Answer format (under 1,200 words)
For each disputed point: your recommendation, the evidence it rests on (cite files), the strongest argument against it,
and the measurement that would change your mind. Then the blind spots.

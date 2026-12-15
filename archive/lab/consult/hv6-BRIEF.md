# Design check: data pipeline and network for expert iteration (Siguo Junqi 2v2 hidden modes)

You are an independent advisor. Do not modify any file. Do not run network commands. Give your own view
first, then the strongest case against it. Challenge the framing if it is wrong.

## Context
Engine HV1/HV3: selective expectimax over per-piece rank marginals (belief Position: each piece has a 12-rank
row; our own pieces are certain), 8 plies, top-2 replies from a hand-made reply law, collisions as public-outcome
chance nodes (no strategy fusion: we never solve sampled full layouts). Findings: hand-written eval terms and more
compute give <= +4 points; a 4.4x-budget "judge" search (wider, width 3) fixes 66-78% of HV1's big errors offline
but scores only 54.1% / 51.25% vs HV1. HV1's reply law has the opponent's actual next move in its top 2 only 44%.
We are starting expert iteration: a small NNUE-style network (policy + value) trained from judge-labelled positions,
later guiding a belief-state search. Latency measured (C++, single thread, AVX2, random weights): incremental
accumulator update for 2 changed squares 2.5 us (hidden 128), value head 0.22 us, policy 0.09 us per candidate,
i.e. ~5.5 us per node with 30 candidates (HV1: ~21 us per node).

## Planned pipeline (step 2)
- Positions: decisions from HV1 self-play (library-dealt layouts), each labelled by the judge search (4.4x budget).
- Input per square (129 squares x 24 features), from the viewer's own observation and belief Position only:
  owner relation one-hot (own / partner / enemy-next / enemy-previous), our 12-rank belief row (own pieces certain),
  public moved flag, public top-rank mass (what others can infer), HQ / camp / rail flags, seat-local row,
  distance to nearest enemy HQ, piece move count; plus ~8 globals (ply, seats alive, team material).
  Board rotated so the viewer's seat is canonical (4-fold symmetry).
- Targets: policy = softmax over the judge's root scores of all legal moves (temperature tau); also the judge's best move.
  Value = win probability mapped from the judge's root value with a fitted per-phase logistic, blended with the final
  result at a small weight (about 23% of decided games swing from <= 20% to a win; draws ~11%).
- Network: first layer = accumulator (linear over 129x24 -> 128, ReLU), value head 128+8 -> 32 -> 1,
  policy head per candidate [32-d value hidden, from-square features, to-square features, move-type bits] -> 32 -> 1,
  softmax over candidates. Trained in PyTorch on CPU, exported to C++, C++/Python outputs checked equal.
- Step 3b: a net-only player (argmax policy) must pass the existing isolation test (swap hidden enemy/partner
  layouts behind an identical observation prefix -> identical move) and replay determinism, before any match.

## Questions
1. Encoding: anything missing that the judge's decisions depend on (e.g. per-seat flag mass at each HQ, partner
   observation in four-dark, collision history), or anything that risks leaking truth?
2. Targets: is a softmax over judge root scores sound when the judge's non-shortlisted moves have only shallow
   (depth-2) scores? Temperature choice? Weight of final result vs judge value?
3. Is the policy head (per candidate, small) adequate, or should it see more context (e.g. the target piece's row,
   attackers near the target)?
4. For the later search: how should the net combine with public-outcome chance nodes and 4-seat turn order
   (PUCT at our nodes, policy-weighted expectation at others?), keeping isolation (opponent/partner nodes using
   public information only)?
5. Top risks you see in this plan.

## Answer format
1. Recommendations per question, concrete.
2. Strongest argument against the plan.
3. What to measure first offline to know the pipeline is right.

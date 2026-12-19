Round 2. The controller has checked your round-1 answer against the code and the data. Agreements are adopted: S1+S3 deferred; C0 follow-up is a learned selector over the hand intents, and if the null intents gain as much as the hand intents, it switches to testing randomisation (D24); a mixed data pool; G2 three-metric proposal goes to the user; double-open gets a second route; decision-weighted log-loss sits next to average log-loss in B7's gate.

Facts you lacked:
- B0 throughput was measured: HV3 four-dark self-play runs at about 4,600 games per hour on 32 threads, so 20,000 games is about 4.3 idle hours.
- The search already updates beliefs at contacts: each collision outcome branch propagates the forced ranks through the inventory, conditioned on the result. What it does not do is re-run the learned HV3 belief (behavioural evidence: moves, retreats, approaches) inside the tree; that model runs only at the root.
- b3-0 (double-open belief) has 64 dev games at 52.3% and no offline log-loss on record.

Remaining disputes. Give a final position on each in under 500 words total:
(a) Your "belief updates inside the search" probe. With the facts above, what exactly is the oracle arm, and what is its control, so that the result measures the value of re-running the behavioural belief at internal nodes? It must be buildable in about an hour with these knobs: truth injection by piece class at the root, and a per-node hook where an evaluation or belief override can be inserted. If it can't be defined that tightly, should it be dropped for now?
(b) S2 depends on two weak sources: b3-0 at 64 games, and an HV2 term of +15.7 Elo at 1.59x time. The user's promotion rule is >= 0.53 plus coherence; there is no time rule yet (the Q3 proposal adds a time ratio <= 1.2). Proposal: run a 100-game smoke at equal nodes first and report the time ratio; then about 220 pairs only if the smoke is >= 0.52. Agree, or what instead?
(c) Stall trigger: "2 days without an adoption" or "3 consecutive non-promoted comparisons or 12 compute hours". Pick one and justify it.
(d) Under P28 (no topping up a sample after seeing results), what is the simplest correct way to reach about 900 games across several runs of at most 60 minutes each? Is a pre-registered group-sequential plan with fixed looks and an O'Brien-Fleming boundary enough?

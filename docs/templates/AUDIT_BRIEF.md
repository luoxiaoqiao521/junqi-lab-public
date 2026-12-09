# Read-only audit request: <ticket>

You are an independent auditor. Do not modify any file. Do not run network commands.
Your job is to find counterexamples and defects, not to approve.

## Context
<game and rules summary; the observation-only constraint; what the design does; where the ticket, code, diff and receipt are in this directory>

## What to look for (report each finding as: claim, exact location, a concrete position or input that demonstrates it, expected vs actual)
1. Information leaks: any path where the choice can depend on true hidden identities rather than the observation.
2. Structural blind spots: does the design behave differently when the relevant actor is the next seat, the partner, or the seat before us; when a seat is eliminated; when captures, reveals or cached state are involved?
3. Gate loopholes: for each acceptance gate, name a defective design that would still pass it.
4. Cost: work or latency that grows with game length, cache state or sample count.
5. Numeric constants without a stated basis; aggregation that one sample can dominate.
6. Determinism: same observation history, seed and budget must give the same choice regardless of call history.

Rank findings by severity. Say explicitly when you are unsure or a needed file is missing.

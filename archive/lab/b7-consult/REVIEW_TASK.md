# Final review of BRIEF_v3.md (merged from your plan and the controller's claude-plan.md)

Review BRIEF_v3.md strictly, <= 800 words. Do not edit files.
1. Fruitless-from-start: for every design decision, gate, fallback and time fence, is there evidence in this directory or the
   code that predicts it cannot succeed or cannot be detected? Name the item, the evidence, and the fix (cut or change).
2. Facts: any number, path or claim in BRIEF_v3 that is wrong (check the code/files).
3. Missing: anything whose absence would likely waste >= 30 minutes of the 6 hours.
4. Expected value: your probability that this run produces a candidate scoring >= 0.53 vs HV3, and the single change that
   would raise it most.
Controller's notes: the j0 fill to 5,000 is already queued (4 x 850 games); s2t (S2 same-time) is finishing.
Disagreements resolved by the controller: Codex starts without waiting for the j0 fill (pipelined via the CPU lock);
gate 0.035 nat (yours); no in-search belief, no mixed pool (both); dead-piece true identities allowed as training labels only.

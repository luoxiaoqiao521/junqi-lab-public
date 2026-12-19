# Controller's independent plan (written before reading Gemini's)

## Core idea: Codex's throughput is set by its inner loop, not its coding speed
- Fast inner loop = offline dev log-loss on h6 (minutes) with a sourced conversion (+0.7..1.0 pt / 0.01 nat). Screens
  (15-35 min each, ~SE 1.5 pts at 900 games) are the slow outer loop: at most 2-3 in 6 h. So: many offline iterations,
  one or two screens. Never screen below expected 0.03 nat.
- Pipeline: CPU-heavy work (game generation, dumps) runs while Codex writes code; training uses CPU when games are not.

## Structure
0. (0-20 min) Reproduce the baseline number: b3-1 and HV1 nll on h6 dev rows (must match NOTES: four-dark ~1.607 / 1.658
   on h1; h6 is new so record both). Start B0 extension 1.6k -> 5k (~45 min CPU) immediately.
1. (20-60) Encoder v2 = raw per-piece public event sequence + the 160 b3 columns (keep what works). Dump j0 and h6.
2. (60-150) Class A: per-piece GRU over events + attention across hidden pieces of the same seat and partner seat,
   residual over log HV1 row, Sinkhorn. Smoke at 1.6k games first. Rule: if A at 1.6k is not within 0.005 nat of b3-1
   refit on the same 1.6k, it is a bug or no signal: one debug round, then class B (GBDT on b3 columns + frozen A
   embeddings + one stacked joint pass).
3. Learning curve 1.6k/3k/5k (3 seeds, fixed epochs). Extrapolated limit at 5k < 0.03 nat over b3-1 -> do not screen.
   Last doubling >= 0.01 -> write the case for raising the cap (generation keeps going on idle CPU).
4. Targeted metric next to total nll: enemy division+ rows (the oracle says most of the headroom lives there) and the
   confident-error count (c6h failure mode). Screen only if both total and div+ improve.
5. (150-240) C++ port + parity + isolation + timing (<= 25 ms/decision; S2 lesson: time ratio rule is binding).
6. (240-330) Screen vs HV3, OBF 150/300/450 pairs on split 1 deals 7000+.
7. If passed early: one iteration of the loop (internal champion: regenerate a few hundred games with the new belief,
   retrain, offline check) -> report, never promote.

## Fruitless review of BRIEF_v2
- F2 double-open transfer: S2 now covers double-open; cut from this run.
- Mixed-pool data / exploration: helps generalisation, not the screen vs HV3 (the belief should model HV3 exactly). Cut.
- Raising the 5,000 cap: only with a curve showing >= 0.01 nat per doubling; otherwise predictably flat.
- In-search belief refresh: expected unknown and plan v2 rated it low; keep only as last fallback.
- More data for hand-feature GBDT: saturated (0.009 nat per 2.4x data). Cut.

## Controller in parallel
Zero CPU use after s2t; hourly read of build/b7/ledger.jsonl; answer questions; prepare S2 promotion packet for the user.

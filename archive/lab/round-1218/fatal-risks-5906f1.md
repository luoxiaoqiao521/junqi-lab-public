# Restart-level risks: consolidated proposal (session 5906f1, discussed with Gemini antigravity-full, 2 rounds)

Status: PROPOSAL for trunk review. Not adopted. Consult files: build/consult/fatal-1218/ (brief.md, round1.out,
round2.md, round2.out). User request 2026-12-18: list fatal mistakes that could force a restart, do not assume the
user or controller is right; discuss with Gemini; hand back to trunk for review.

Legend: [C] = controller verified in repo; [G] = from Gemini, verified by controller unless marked [G-unverified].

## F1 Search does not convert compute in hidden modes (new, from Gemini) — restart-level
- Evidence: "cap cost 0 (measured fact, hidden modes)" tests/c1w/LEDGER.md:103 [C]; learned-part gains per generation
  stuck at +30..35 Elo on library deals (ladder) [G]; N5 (45 min) was dropped from the 12-18 order D5 [C].
- Risk: unifying code (F4) and automating the flywheel around the current selective-expectation tree, then finding
  N7 (sampled worlds + full-information search) is needed, reworks the whole pipeline.
- Correction: run N5 now (in parallel with F2's replay check); if still flat, run the N7 probe against HV8 (state
  layout protocol). Their verdict decides which search goes into core.

## F2 Open rules under the training profile — restart-level for the open items only
- v2 profile (champions; tests/do1/model.h:29 asserts 71) [C]: user ruling + external QQ-format evidence for
  marshal_death.reveal_flag and draw limit 71; external evidence only (no ruling) for bomb_vs_flag / bomb_vs_mine.
  Open: R1 turn order / first seat, R3 reveal on collision, R6 draw unit and reset, R7 piece handling, R9 ally attack,
  mine_survives (single source), elim.no_legal_move (training profile only), terminal.priority (experimental),
  topology A4-A6 [C][G].
- Human records: only 334 / 3,873 pass our referee; failures mostly retirements/skips (B8 census) [C].
- Correction: replay-check B8 cause codes (2-3 finished QQ replays per code; allowed by red line 1), R6 and
  elim.no_legal_move first. Add a rule-sync gate: no new self-play data or model (flywheel, B5-DO) until the check
  says the v2 profile stands or the user rules a change. Record the rule-profile hash in each ladder row.
- Fix in archive/lab/round-1218/review-5906f1.md: N11 spec says "70-ply limit" citing config/ruleset.json; champions
  use v2 = 71 [C].

## F3 Layout-chooser gain may be exploitation of a fixed opponent — restart-level for the lineage metric
- Evidence: +124 Elo measured with opponent on library deals and belief trained on library-deal games [C]; HV8
  0.591 on chooser layouts vs 0.544 on library deals, unexplained (hv8_final.json known_weakness) [C]; HV8 anchor
  run skipped (c1w LEDGER:78) [C]. Note: flywheel round 1 does not retrain beliefs; round 2 (N6) does [G][C].
- Correction:
  (a) Run HV8's missing anchor.
  (b) Exploitability test with two separate contrasts: chooser side vs library side whose belief is adapted to the
      chooser distribution; and HV8 vs HV7 with both beliefs adapted. (Budget may exceed 45 min if adaptation needs
      fine-tuning data [G-unverified].)
  (c) B5-DO: a mirror "both choosers" test is always 0.500; evaluate vs an opponent whose belief is adapted to the
      chooser distribution, not the plain asymmetric HV7 protocol.
  (d) Entropy floor for the chooser waits for B9 (families + mirrors); the R1-R4 pool is ~890 rows.
  (e) B10 mixed pool in flywheel round 1 regardless of (b): single-champion self-play saturates (B0 notes).

## F4 Champions are chains of copied search code under tests/ — rewrite-level
- Correction: one player library in core covering four-dark and double-open; frozen champions keep their frozen
  executables (hash) as the historical yardstick (do not re-derive them from the new library); parity checked once at
  the port. Timing: after F1's verdict and F2's rule gate, BEFORE flywheel round 1.

## F5 Yardstick: in-lineage only, three promotion protocols mixed, human goal has no metric
- Promotions mixed: both library -> asymmetric (HV7) -> both chooser (HV8) [G][C].
- Correction: fixed non-gating gauntlet at each promotion (HV1/HV3/HV5, library and chooser layouts, plus a
  double-open arm); ladder fields mode, layout_protocol, superseded_by, rule hash. Human side: belief calibration +
  outcome prediction (not move imitation), only after B4 seat-type check (human vs QQ AI); the 600-game split is not
  possible until B8 fixes the referee (334 pass); open the sealed set once per human-metric version.

## F6 (not restart-level) Process rules
- 60-minute rule (user, memory): replace "run must finish in 60 min" by "checkpoint + verdict every 60 min".
- Preregistered gates need a feasibility check before registration (the C1w spread gate 150 was infeasible at 127).
- BACKLOG out of sync: the "now" line vs D5, S2/B5/B7 still "pending", N4/N6 still say HV7, B8 "in progress" though
  the fork is not running [G].

## D1 Draw-seeking — NEEDS USER RULING
- Gemini and controller agree: a gate in the leaf (hard or smooth band) gives search an incentive to worsen its
  position to enter the zone. Incentive-compatible form: one W/D/L model for both sides, leaf
  = antisymmetric logit(P(W)+0.5 P(D)) keeping the existing "- b*hand/10" residual structure (not a difference of
  scores then logit).
- Conflict: the user ruled "do not put the clock features in directly" and trunk recorded "leaf = C1w outside the
  zone". The incentive-compatible form puts clock features in the model; it also seeks draws whenever expected
  score < 0.5 (e.g. P(W)=0.40, P(L)=0.48), which is optimal for score but broader than "only when win chance is very
  low". Clock-blind self-play data may also teach spurious "stalling = draw" correlations.
- Options for the user: (A) keep the zone gate as ruled (accept the exploit risk; add a test that search does not
  give up material to enter the zone); (B) revoke the ruling and use the W/D/L form, with acceptance reported per
  no-progress bucket (clock < 30 vs >= 45): change rate where P(win) > 0.35, realized draw / loss change.
  Controller recommendation: B, because A's value jump is exploitable by our own search.
- Either way N11 draw work waits for R6 (F2).

## Proposed order
1. B8 replay check (R6, elim.no_legal_move, cause codes) || N5 (45 min) -> N7 probe vs HV8 if N5 flat.
2. HV8 anchor + F3(b) exploitability test.
3. Rule-sync gate passes -> F4 core library (both modes).
4. Flywheel round 1 on the core library with B10 mix (N11 per-seat; draw part per user's D1 ruling and R6);
   B5-DO evaluated per F3(c).
5. Flywheel round 2 (N6 belief retrain), N9, N14 as already planned.

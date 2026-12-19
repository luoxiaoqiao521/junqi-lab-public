# Merged plan v2 (controller's synthesis of your round-1 plan and its own draft). Please critique.

Verified against the code since round 1:
- The truth-injection masks already exist in the scratch player: 1 enemy all, 2 partner all, 3 enemy flag, 4 enemy mines+bombs, 5 enemy division and above, 6 enemy moved pieces exact, 7 enemy moved top pieces exact.
- The substitution test binary supports TRUTH_SUB (move chosen with the masked truth), FOLLOW=k with FOLLOW_TRUTH (the oracle keeps the seat k more moves) and RUNNERUP (chaos baseline). D3 cases: 500 decisions per mode.
- P78/P79 are on a branch not yet merged (they are rules from today; treat them as in force).
- The 25.6 us excludes encoding; the encoder cost is not measured yet.
- The user explicitly asked for this Codex run; P63 (no Codex workers) is overridden for this run by the user.

## Block 1 (0:00-2:30, cap 3 runs): OL1 end-to-end
- Run 1 (<= 45 min): resume the paused leaf-dump queue, train 3 seeds with a fixed number of epochs (no early stopping; the OL0d instability came from early stopping on training-split layout families), and measure encode + inference us per leaf.
  - Gate 1: ensemble log-loss on dev leaves <= -1.5% vs the hand logistic, CI excluding 0.
  - Gate 2: encode + inference <= 29 us, or one 20-minute optimisation attempt (AVX2 build, all seeds in one first-layer pass, smaller hidden layer).
  - Fail either gate: record and switch to Block 2.
- Run 2 (<= 55 min): the isolation test with the leaf net (P56) and the move-change rate in real search >= 5% (P32). Then a fixed-sample 300-pair screen vs HV3 on fresh split-1 deals (1600-1899), with ms per move for both sides.
  - Below -1 SE: close D14.
  - Within +-1 SE and raw < 0.53: record and switch, no confirmation.
  - At least 0.53 after shrinkage, or raw at least 0.55: Run 3 confirms with ~450 fresh pairs (1900+).

## Block 2 (2:30-5:30, cap 3 runs): stratified belief headroom, then one prototype
- Run 1 (<= 50 min): a D3-style 5-move oracle (TRUTH_SUB + FOLLOW=4 + FOLLOW_TRUTH) in four-dark, one arm per mask:
  - 2: partner (the D11 side)
  - 5: enemy division+
  - 6: enemy moved exact
  - 3 + 4: flag, mines and bombs
  - 1: all enemies, as reference

  Each arm is compared with a runner-up baseline on the same decisions; n = all changed decisions out of 500, plus 500 more fresh decisions if needed for power.
- Branch rule, pre-written:
  - Largest arm at least +0.04 over the runner-up, and at least 1.5x the second arm: build a prototype for that class.
    - Partner: a partner-identity belief model.
    - Enemy top pieces: a decision-point-weighted top-piece belief head trained on truth labels. Its offline gate is log-loss at the changed decisions, not on average. This is the D09 guard.
  - All arms below +0.02: no cheap single lever. Write the attribution report and stop.
- Runs 2-3 (<= 2 h): prototype, offline gate, then a 200-pair screen only if the offline gate passes and the move-change rate is at least 5%.
- Not covered: Gemini's item (2), staleness of the root belief inside the search. There is no hook for it today; building one is a separate probe.

## Block 3 (5:30-6:00): close-out
No new heavy run. Run `runq` check, verify the manifests, run `check.ps1` under pwsh, write the ledger and a receipt on the Codex branch, and list the resume commands.

## Self-correction
- **Ledger:** one JSON line per run on the branch: hypothesis, pre-mortem, primary metric, value, SE, minutes, cumulative minutes for the direction, verdict, next step from the map.
- **Hourly checklist:** your four groups — direction budget, CPU use, power and data hygiene, baseline and alignment.
- **Switch triggers:** yours, plus two runs in a row without a >= 1 SE movement, and "the power needed for a decision exceeds the remaining time".

## Questions for you
1. Is the stratified probe above sufficient and correctly powered? Which arm is missing?
2. Is the decision-point-weighted belief head a sound D09 guard, or does it have a known failure mode?
3. What is the single most likely way Codex wastes the 6 hours under this plan, and the cheapest mechanical guard against it (not more wording)?
4. Should Block 1 Run 1 be shortened further? For example, is there an even cheaper first signal to kill OL1?
5. Anything in the order you would change now. Keep it under 700 words.

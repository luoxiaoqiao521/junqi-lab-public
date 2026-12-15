# FG cycle 3 (rules v2): empty-cycle retrospective and direction review (controller, 2026-12-13)

Verdict: empty. No candidate that changes play was accepted. The equivalent speed pack was promoted (champion `v51pack`, 343,680 -> 429,439 nodes/s, 1.25x, converted +16.2 Elo).

## Evidence (worker receipt, `data/derived/forge/rv2-hour3/`)
- G6 (prune exchanges that lose by the collision table): cycle-2 screen +134.3 Elo at 19 deals; confirmation (0/+20) H0 at 86 deals, -44.7 [-80.2, -8.1]; independent equal-time screen H0, -36.3. The early screen was a false positive amplified by early stopping (winner's curse).
- G9 (logistic move-ordering policy, depth reduction for quiet moves outside top-k): depth 2.77 -> 3.31 at equal nodes, but screen H0 at 46 deals, -15.1 [-72.8, +45.6].
- Node doubling: 10k->20k +107.5; 20k->40k +50.4 [+10.3, +90.3] (H1 at 118 deals). Returns per doubling are falling.
- Profile of the champion: core `step` 59.31%, capture generation 16.48%, leaf evaluation 12.70%. `step` is the rules core and cannot be replaced inside the forge.
- Champion's losses by phase: almost all are flag captures in the middle and late game; the rest are 71-move draws in long games. Judged strict mistakes of the champion: 4 in 5 games, all quiet moves.

## 疏漏 (oversights)
- Accepted G6 at the screen as "promising" in the user summary with a +134 estimate, although early stopping inflates the estimate; the brief noted the bias but the summary leaned on the number.
- Expected large speed returns from the 10k->20k segment and extrapolated; the 20k->40k segment is half as large.

## 不足 (shortfalls)
- Six search-shape and hand-term candidates (G3, G4, G5, G6, G8, G9) were chosen by controller intuition, without counting how often each one's trigger occurs in the champion's actual losses. The champion loses by flag capture; none of the six targeted flag defence directly.
- The evaluation weights are still hand-set (from v3) and have never been fitted to outcomes (G7 deferred twice).

## 改进 (improvements)
- Report screen estimates as "screen passed, estimate biased" until confirmation; never quote an early-stop Elo as a gain.
- Every new candidate must name its target loss mode and its trigger frequency in the champion's losses before entering the arena (extends the entry gate; mechanical in the forge).
- Direction for cycle 4: (1) G7, a per-phase outcome-fitted evaluation on the champion's self-play (supervised fit with held-out deals; C02 allows per-term fitting with locatable evidence, not global SPSA against v3); (2) flag-defence diagnosis on the champion's flag losses (which threat was missed, how many moves earlier) to source the next candidates; (3) the explorer round, now that `facts.md` exists. Speed beyond the pack needs a core `step` optimisation ticket (rules core, golden logs), queued separately.
- Two consecutive empty or invalid cycles stop the loop and go to the user (rule of `9d0b962`); this is the first.

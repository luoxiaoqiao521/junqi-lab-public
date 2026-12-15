# FG cycle 4 (rules v2): second consecutive empty cycle; loop stopped for the user's direction (controller, 2026-12-13)

Verdict: empty (second in a row). Per the rule of `9d0b962`, the loop stops and the direction goes to the user.

## Evidence (worker receipt; `data/derived/forge/rv2-hour4/`)
- Flag-loss diagnosis, no new games: 1,167 flag captures in 613 of 618 lost champion games. 979 were a capture already one move away or a long railway raid. Within the 8 moves before each capture: 153 provably defendable (60 with the earliest defence inside the window), 383 only by blocking the actual route, 232 not defendable, 399 undecided within budget.
- Two diagnosis-driven features (flag-shell term, two-move team threat) fired in 612/613 games (not discriminative) and failed the screen (+10.4 and -6.6 Elo, biased estimates).
- G7 outcome fit (continuous phase blend, L2 toward current weights, mixed budgets, 160 games): held-out Brier worsened 0.11594 -> 0.12969; screen H0 (-54.7, biased).
- Champion `v51pack` unchanged (439k nodes/s). Sentinels and checks passed.

## 疏漏
- Both warning features lacked a control: positions where the flag was defended at the same phase. Without it, a warning that fires everywhere looks relevant.
- G7 was fitted on 160 games with 32 held out, too little for a stable fit.

## 不足
- Four cycles produced only equivalent speed-ups for full visibility; the candidate ideas did not come from measured differences between won and lost positions.

## 改进
- Any warning or evaluation feature must first show, on matched won-versus-lost positions at the same phase, that it fires earlier or more often in losses (a discrimination check), before the entry gate.
- Outcome fitting needs roughly 20x the data (thousands of games, cheap with the forge) before it is retried.

## Direction options for the user (controller recommendation first)
1. Recommended: make stage 2 (double-open) the main thrust now. Full visibility has flattened (four cycles, only speed accepted; the stage-1 exit condition "gains have flattened" is met in substance). Tickets BD3 (belief packages) and DO1 (belief-chance search probe) are dispatched.
2. Cheap full-visibility strength without new algorithms: run the champion at a larger budget where time allows (20k -> 40k nodes measured +50 Elo).
3. One bounded full-visibility retry: G7 with about 20x data and the matched-position discrimination check for any new feature.
4. The explorer round (several models, independent hypotheses) restricted to the 153 provably defendable losses as its target set.

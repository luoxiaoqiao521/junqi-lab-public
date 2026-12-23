# setup findings

## Current best values
| Item | Value | Evidence |
|---|---|---|
| Layouts of djh1 | 48 chosen library layouts, `build/layouts/choice.json` (tests/p3b/layout_choice.py) | mean +0.043 +- 0.018 over ordinary human layouts, 300 fresh deals per opponent (2026-12-23): djh1 +0.063 +- 0.029, gen18118 +0.064 +- 0.028, gen11916 +0.002 +- 0.029 |

Read with care: the layouts were selected by 17,000 games against djh1 and gen18118; on gen11916, the independent examiner, 900 more
fresh deals gave +0.025 +- 0.016, both samples together +0.019 +- 0.014: probably there, but smaller than on the opponents used for choosing. The gain
counts only where a player chooses its own layout; never mix these scores with matches where both sides play the same kind of layout. Before: self-chosen
layouts gave HV7 +123.9 Elo over HV5.

## Tried and failed, and why
- varied-layouts (2026-12-23): varied-layouts: NOT RUN. Withdrawn 2026-12-23: it would have invented more layouts by swapping pieces, but the user means layouts from the library of 10,000+ real ones (LAYOUT-library-matching)

## Open questions
- Do layouts beyond the library (legal swaps in good layouts, `layout_choice.py grow`) win more, also against gen11916?

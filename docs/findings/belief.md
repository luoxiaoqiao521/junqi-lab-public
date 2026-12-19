# belief findings

## Current best values
| Item | Value | Evidence |
|---|---|---|
| Information ceiling (HV14, DJ rules) | all +560, marshal +199, bombs +192, bombs plies 0-39 +91, flag +17 (n.s.) | gap-s2b, 150 pairs per arm |

## Tried and failed, and why
- gap-s2c (2026-12-19): gap-s2c withdrawn after 118 games: the belief hint turned every cell below p=0.5 into 'not a bomb', clearing the true bombs whenever belief was diffuse (false certainty, not a belief measurement); replaced by an abstaining hint (bomb at p>=0.85, not-a-bomb at p<=0.05 from 64 worlds, per-seat count guards) in gap-s2d
- gap-s2b (2026-12-19): information ceilings for HV14 under DJ rules (150 pairs each, vs itself): all enemy kinds 0.962+-0.009 (+560 Elo); enemy marshal 0.758+-0.023 (+199); enemy bombs 0.752+-0.021 (+192); bombs only in plies 0-39 0.628+-0.024 (+91); flag 0.525+-0.026 (+17, not detected). Marshal and bomb identity are the large levers; flag knowledge is not. Arm none is 0.5 by seat symmetry (not a real A/A).
- gap-s2 (2026-12-19): gap-s2 (oracle ceilings, passes off, CPU eval_vs) stopped after the first arm because the rules changed to DeepJunqi's (passes on); rerun as gap-s2b on the GPU evaluator

## Open questions
- How much of the bomb ceiling does DJ belief v4 capture (gap-s2c, paired with the truth bomb40 arm)? Same question for the marshal.

# Rapid iteration engine (RIE): proposal (2026-12-19, trunk junqi-lab-83; awaiting user go-ahead)

User request: iterate orders of magnitude faster, with an engine that observes problems quickly and keeps evolving.
Honest framing: no single factor gives 10,000x. The loop has separate legs, and each has its own multiplier. The
product of the realistic factors is about 100-1,000x on the measurement and observation legs; idea generation and
engineering stay bounded by people/agents, but automation takes routine work off them.

## Where an iteration's time goes today (measured)
- Measurement: bridge matches over stdin pipes, HV11 search 0.14 s/move; about 200-700 games/h; a 450-pair
  confirmation takes 1-2 h. DJ search 6.8 s/move on CPU makes it unmeasurable here.
- Observation: problems are found by hand-written probes (MD1, OP1, D08 traces), one question per probe, hours each.
- Decision loop: me (token-bound, single session) plus a GPU session; every step waits on a reply or a review.

## Multipliers (each measurable)
| Leg | Mechanism | Measured or source | Target factor |
|---|---|---|---|
| Games per hour | In-process batched arena: DJ C++ Batch referee plus one batched network forward for all games (no pipes) | probe build/p1/batch_probe.py: DJ vs DJ, batch 64, CPU 16 threads: 96 moves/s ≈ 1,900 games/h (vs 200-700) | 3-10x CPU now; 30-100x with GPU batching / a cloud 4090 (DJ docs: 4 TITAN Xp ≈ 36k games/h) |
| Games needed per verdict | Variance reduction: common layouts and seeds (already paired), value-head control variates, decision-diff evaluation (score only positions where candidate and champion disagree, continue with a fixed rollout policy), sequential OBF (already) | standard CRN/control-variate results; to be measured as SE per game | 5-20x |
| Screening cost | Calibrated offline proxy on a fixed position bank (agreement with search targets, value-head regret), validated against game results before use; games only for promotion | proxy-to-goal rule: no proxy counts until calibrated | 10-100x for screening |
| Problem observation | Observatory: every batch of panel games is mined automatically (DJ value drop ≥ threshold = decisive moment), clustered into families (bomb attacks, flag defence, draw loops, partner blocks, boxed seats), with counts, exemplars and trends on the data panel | D08 was found this way by hand in minutes once the trace existed | hours to minutes per question |
| Routine sweeps | Autopilot: config-driven experiments (search knobs, temperature, draw guard, penalties) run, gate (OBF) and write ladder rows by themselves; I review summaries only | removes my quota from routine runs | frees agent time for new ideas |
| Elastic compute | Cloud GPUs for bursts (budget pending) | $0.3-0.6/h per 4090 | linear in spend |
| Parallel agents | Several sessions on disjoint tickets with one trunk (already two) | working since tonight | 2-4x on engineering |

## Self-evolving part
The engine that keeps improving is the learning loop itself: league self-play generates data, training improves the
policy, the batched arena gates it, and the observatory turns new failures into new training opponents and targets.
Each promotion makes the data and the opponents stronger; the gates keep it honest.

## Build order (local first, free)
1. R1 batched arena for DJ-format policies (HV13, P3B nets), paired layouts, all panel opponents that are
   policies. Gate: ≥ 5,000 games/h on this machine and score parity with the bridge on 200 games.
2. R2 variance reduction (decision-diff plus control variates). Gate: SE per game measured; ≥ 5x fewer games for the
   same SE on a known pair (HV12 vs HV13).
3. R3 observatory on the data panel (auto mining plus clustering). Gate: rediscovers D08-type and draw-loop
   families unaided.
4. R4 autopilot sweeps with OBF gates writing the ladder.
5. R5 cloud burst when the budget is approved.

## Superseded (2026-12-19, controller self-review + Gemini review, build/consult/rie-1219/round1.out)
Logical errors, all confirmed:
1. It duplicates DJ tooling: batched arena, adaptive evaluation, Elo league with cluster SEs, CUDA rollouts, search
   evaluation, workbench.
2. Throughput was overstated. DJ greedy games average about 354 plies (four-dark-search.md), not 180, so the CPU
   probe is about 980 games/h, not 1,900. The 5,000 games/h local gate is physically unreachable. The real
   bottleneck is the missing NVIDIA GPU (DJ search 6.8 s/move on CPU vs about 0.5 s on a TITAN Xp).
3. The proxies are biased:
   - Decision-diff truncates multi-move and partner effects.
   - Value-head control variates are biased, because the candidate shifts the state distribution and the DJ value
     head is miscalibrated (+0.329 predicted vs +0.164 actual in one band).
   - DJ's own docs show value-drop proxies giving false positives that lost in real games.
   - The speed factors were unsourced.
4. Observatory: value drops are confounded by other seats' moves and hidden-piece reveals, and selecting on
   outcomes biases the result. Hand-defined failure families cap what can be found. The D08 "gate" was a fixed
   rule bug, not a policy flaw.
5. Autopilot sweeps writing the ladder through OBF are multiple testing (optimizer's curse).
6. Nothing in it serves the human-advice goal.

Replacement (to be confirmed by the user):
- S0: a controlled fork of DeepJunqi (Apache-2.0, LICENSE kept, our layer separate). Belief v4 is already
  downloaded.
- S1: a $1-3 cloud check of DJ CudaBatch and search speed.
- S2: local QQ replay adapter, human layout holdout and an advice benchmark.
- S3: a thin gate layer (fixed panel, OBF on the dev set, a locked 450-pair confirmation set, no auto-promotion
  from sweeps).
- S4: price and improve DJ search plus belief v4 on cloud (SNR, root shrinkage, 2-ply), with unbiased
  counterfactual regret analysis instead of the value-drop observatory.
- S5: the QQ practice workbench on DJ's utils/web.py, plus local inference speedups.

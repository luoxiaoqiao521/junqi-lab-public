# Parameter review: my answers, written before reading Gemini's (2026-12-20, trunk junqi-lab-1d)

Facts: djt4 approx_kl about 0.003 per update (flat from update 1 to 56), grad_norm about 1.9 with clip_rate 1.0 (gradient clipping fires every step), entropy 1.83 to 1.72, draws about 7%. Each update takes about 6.4 min (rollout 229 s, optimize 154 s). Panel vs HV14 rises from about 0.51 (updates 2-16) to about 0.58 (updates 30-54).

1. **Learning rate.** Per-update KL 0.003 is small: the policy barely moves each update, and the gain came slowly but steadily. Linear 1/8 scaling was conservative. Adam normalises the gradient scale, so the noise argument for linear scaling is weaker. Candidate: lr ×2.8 (√8 rule, 3.5e-6), with the stop lines kept. Expected: faster gain per hour; risk of the entropy drift seen in djt3 at 1e-5.
2. **Minibatch 512 vs 2048.** It matters less than lr, because Adam plus gradient clipping at every step make the step size mostly lr-bound. Adding gradient accumulation is a code change to DJ's trainer; it is worth it only if the lr A/B wins and we want to match DJ exactly.
3. **lr schedule.** Not now. With a fixed budget of 16 h a constant lr is fine; decay matters near convergence.
4. **Clip, entropy, KL.** Keep them. The clip ratio is not the binding constraint (KL 0.003 is far below a clip-0.2 regime), and entropy is stable.
5. **Opponent pool.** Pure self-play has shown no regression vs HV14 or gen18118. A 10-20% frozen-champion mix is insurance against cycling; second A/B, not now.
6. **Lineage overfit (F1).** The cheapest non-lineage signal is a short exploiter run vs a frozen HV15 (DJ trainer, greedy_fraction 1, opponent = HV15) plus the human-move agreement later. For this session: E-pool and strong as a floor, and a human-layout set if available without identifiers.
7. **First A/B.** The lr A/B (F4). Fork at the same checkpoint, same update count, panel plus a 200-pair screen, then a 450-pair confirmation for the winner vs HV15.

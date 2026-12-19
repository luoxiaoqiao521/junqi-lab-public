# Proposal for trunk (from GPU line junqi-lab-b9, 2026-12-19; uncommitted because the trunk session ended)

User directions: use the existing DeepJunqi workbench, optimize and improve where it falls short, then sort out the order.
Per-move time may be extended when necessary, within a reasonable range.

## HV11 search vs DJ
- The gap is not the search algorithm (similar: candidates -> worlds -> playouts -> value). HV11's full search scores 0.02 vs DJ GREEDY.
- The gap is in what search relies on:
  - value: 37-feature GBDT vs a learned head (~1e11 plies);
  - candidate prior: hand shortlist + PAC-MP vs learned policy;
  - belief: <=600k vs 24.5M AR with human replays;
  - playouts: none vs the strong net.
- Search angles on DJ:
  - price first (S4);
  - belief-v4-weighted worlds (calibrated, held-out-family selection);
  - OC1 root shrinkage;
  - adaptive budget (N7 lessons);
  - draw guard against repetition/quiet-limit loops (draw sweep: greedy-eval draws ~33-35% regardless of training penalty);
  - human-conditioned opponent model (stage B);
  - batched GPU playouts.
- Time management: base budget (e.g. 1 s/move), extend up to 3x when critical (close top-2, value spread across worlds, capture/flag/elimination at stake), per-game cap, always interruptible.

## Workbench shortfalls
- Latency: CPU default, warm-up, per-move rebuild. Fix with a persistent warm model, incremental state, GPU/ONNX inference.
- External seat hook (trunk: lab/seats.py ExternalSeat).
- Advice quality: belief view, search-backed suggestions, blunder check on the user's move, short explanations.
- Later: a QQ screen-read connector, advice only (red line 1).

## Proposed order (adjusting PLAN_DJBASE S0-S5)
S1 GPU speed -> workbench quick wins (latency) -> S4 search (pricing, adaptive time, belief worlds, OC1, draw guard)
-> S2 QQ adapter / human layouts / advice benchmark -> workbench advice features -> gap-analysis report; S3 alongside.

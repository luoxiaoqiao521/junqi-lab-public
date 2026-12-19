# Consult: how to get the most out of a 6-hour autonomous Codex run (independent plan)

You are advising the controller of a four-player Junqi (Chinese military chess, hidden pieces) AI research project.
Read every file in this directory. Do not edit anything. Answer in English or Chinese, <= 1,500 words.

## Goal and why
- Goal metric: a new four-dark player scoring >= 0.53 vs the champion HV3 on fresh deals (promotion line), aiming 0.58.
  Only adoptions on the ladder (ladder.jsonl) count as progress. Last adoption was 3 days ago (stall rule active).
- Within ~1 hour the user will start Codex (gpt-6.3-astra, "ultra" effort, persistent/continuous mode) for 6 hours on a
  single machine: 32 CPU threads, CPU-only torch (no usable GPU), ~4,600 HV3 self-play games/hour at full CPU, a
  900-game screen takes ~15-35 minutes. The current brief is BRIEF_v2.md (goal + hard constraints, design left to Codex).
- The user's request: think as hard as possible about how to squeeze the ultimate performance out of Codex's
  continuous mode so it does training and optimisation for us and iterates on the core (belief) content. Decide the
  details of each sub-judgement. End with a review that removes anything whose outcome is predictably fruitless.

## Facts you must respect (details in the files)
- Learned belief is the only learned lever ever adopted (HV3: +52.5 Elo at promotion; re-measured 0.549 +- 0.015 on 450
  fresh pairs = ~+34 Elo). Conversion ~ +0.7..1.0 point per 0.01 nat of dev log-loss. Promotion needs ~0.03-0.045 nat.
- Belief headroom (truth, diagnosis only): moved enemy pieces exact 69.5%, all enemy 95.3% vs HV1.
- Closed / capped: coaching intents (C0: -0.022), hand rules and info terms, reply prediction, more nodes in hidden
  modes, leaf value nets (OL1). Hand-feature GBDT belief saturated (~0.069 nat over HV1). c6h's joint GBDT: ~0.019 nat,
  200-pair screen 0.4875 (underpowered; confident errors rose 85 -> 92).
- Tonight S2 (double-open: HV1 + b3-0 belief + HV2 term) passed an equal-node screen 0.545 on 300 pairs but costs 1.63x
  time; the user's promotion rule is time ratio <= 1.2 (same-time check running).
- Red lines: player sees only its own observation; truth only as label or marked diagnosis; isolation test before any
  screen; fresh deals; fixed samples; no cloud for this run; never edits main.

## What to produce (your own plan, not a critique of ours)
1. The run's structure: how Codex should spend 6 hours to maximise P(adoptable candidate) x size, including how it
   iterates (internal champion ladder? multiple model classes? ensembles? data generation in parallel?).
2. Each sub-judgement with a concrete rule: model class(es) and size given CPU-only training and a <= ~25 ms per
   decision inference budget; data (how many games, extend beyond the 5,000 cap or not, mixed opponents or not);
   offline gate and the conversion it relies on; when to port to C++; screen sizing; when to abandon a line; how to
   use idle CPU; checkpoints/resume; what the controller (Claude) should do in parallel.
3. A "fruitless from the start" review: list every idea in your plan and in BRIEF_v2.md that available evidence
   already predicts will fail or cannot be detected, with the evidence, and cut it.
4. The top 3 risks that would waste the 6 hours and the cheapest early check for each.

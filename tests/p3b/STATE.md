# P3B state (trunk junqi-lab-b9 [05279a]; user 7-h window to 2026-12-19 05:40Z: review items proceed as recommended)

Resume here. GPU runs via build/panel/launch_wmi.ps1; CPU via `python tools/runq.py run --detach`.

- P3B-0B PASSED (docs/REPORTS/p3b-0b.md): DirectML 6x256 956 pos/s, 8x384 440 pos/s (batch 128), CPU-identical.
  DirectML shims in tests/p3b/bench0b.py: one_hot by comparison; int inputs -> int64, global -> float32; phase_scale float;
  board features on CPU (use_cpu_features).
- P3B-0C data: tests/p3b/imitate_data.py, lc1 50000-57687 all-random-library games -> build/p3b/imit-*.npz
  (2,881 games, 502,287 positions; ~15% of games cut at a ply the DJ referee rejects, earlier plies kept).
- P3B-0C imitation: tests/p3b/imitate_train.py -> build/gpu/p3b/imit1 (6x256, 3 epochs), log build/gpu/p3b/imit1.log.
- Eval: tests/p3b/eval_vs.py <model.pt> <pairs> <seed0> [strong|railguard|...]; random init scores 0/4 vs strong.
  Reference: HV11 vs strong 0.739, vs railguard 1.000 (P3B-0A).
- Next: eval imit1 vs strong (50 pairs); then PPO short run (needs a DirectML PPO loop: self-play in DJ Batch env).
- 03:31Z confirm wave 1 (225 pairs, deals split 1 61000-61224): PPO seg3 vs HV11 0.637+-0.024 (401 clean games; 49 D08-diff
  games excluded; conservative all-diff-as-HV11-wins 0.568); draws 39%. Wave 2 queued (61225-61449, build/queues/p3b-conf-2.json).
- DJ observation isolation: mover sees only own 25 pieces at start (partner hidden). Swap-truth test on DJ obs path + our net still owed.
- Open question to user (12-19 03:35Z): keep from-scratch route vs build on DeepJunqi (its referee/pipeline/weights, CC BY-NC-SA
  for weights) with our QQ rules, human data, search/belief and practice advice on top. Recommendation given in chat: build on DJ.
- 05:30Z: HV12 = PPO seg3 (trunk), HV13 = DJ gen18118 greedy (trunk, DJ-derived). seg5 vs HV12 screen futile (0.508/150).
  Draw sweep from HV12 (50% frozen HV12): self-play draws 0.5 -> 2.1%, 0.8 -> 1.9%; eval vs HV12 queued (ev-dsw-*).
- DJ warm-start arm djw1 running (build/gpu/p3b/djw1.cmd, 3x45 min, seg*-ema.pt too): init DJ gen18118 converted
  (tests/p3b/dj_convert.py, logit-identical), pool DJ+HV12+snapshots, EMA .9, GAE .95, lr 1e-6, KL .01. Gate: screen vs HV13.
  Throughput is low (8x384, history 256, CPU features): a few hundred games/h -> fine-tune only.

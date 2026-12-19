# C1 ledger (sub-agent c1, controller d11826) — HV2 flag-risk term refit on more/newer data

Goal quantity: paired game score vs the champion (HV5 four-dark, HV6 double-open). Promotion line 0.53, aim 0.58.
Outputs (local only): D:/junqi-lab/build/c1/.

## Step 1a: sanity (before any new fit)
- tests/c1/fit2.py sanity on the original rows (data/derived/hv2/f1-{0,1}.f32): OOF numbers equal tests/hv2/NOTES.md
  exactly (DO: risk 0.20656 trees / 0.20770 MLP, win 0.52509 -> 0.52196, -0.60%, lambda 39.904;
  FD: 0.21063 / 0.21318, 0.52641 -> 0.52004, -1.21%, lambda 60.443). Refit on all rows reproduces
  v1-0-gbdt / v1-1-gbdt (max |logit diff| 0 / 2.8e-17), so the Python .model reader is exact.
- Rebuilt extractor (build/c1/ex0.exe, current tests/hv2 sources) reproduces f1-{0,1}.f32 byte-for-byte on the first
  20 g1 games per mode.

## Belief alignment decision
- The term runs on leaf Positions derived from the champion's root belief: HV5 = B7 a01vote native net over HV3 b3-1
  (four-dark); HV6 = HV1 root + b3-0 (double-open). v1 was trained on HV1-root features.
- Aligning is cheap: two extractors that call the champion's own root code (tests/c1/extract_fd.cpp, built with the
  exact HV5 compile profile and generated headers; tests/c1/hv6/extract_do.cpp from the hash-verified HV6 snapshot,
  include paths only adjusted). 20-game timing: ~0.8 s/game (FD aligned, 4 workers) vs ~0.4 s/game original.
  Keys identical; per-column correlation with HV1-root features 0.984-1.000 (largest shift: mines next to HQ).
- Decision: the GATE is evaluated on aligned rows (what the term sees in play). Two training recipes compete:
  A = aligned rows (OOF on the gate games); B = original HV1-root rows (plus extra disjoint games where available).
- Leakage guard: B7's net was trained on j0 9800-14399 and calibrated on 9400-9799, so aligned four-dark rows use only
  j0 14400-17905 (3,506 games B7 never saw). b3-0 was trained on g1 (2000-2499), so double-open aligned rows use g3
  3500-5499 (2,000 games). Recipe B adds HV1-root rows from disjoint games to every training fold
  (FD: j0 9800-14399, 4,600 games; DO: g1 2000-2499, 500 games = f1-0.f32).

## Preregistered gate (written before any fit on the new data)
Rows: aligned gate rows above, 5 folds grouped by game (HV2 fold seed). Model kind per recipe: lower OOF risk
cross-entropy among {gbdt, mlp} (HV2 rule). Recipe choice: lower OOF win cross-entropy (A vs B).
Baseline: v1-1-gbdt (FD) / v1-0-gbdt (DO) on the same rows (out-of-sample for v1: different games).
Win cross-entropy = HV2's logistic win ~ 1 + hand/10 + (g(them) - g(us)) on the side-to-move rows.
- G1 (model quality): Delta = (CE_v1 - CE_new)/CE_v1 >= 0.20% AND game-cluster bootstrap one-sided 95% lower bound > 0.
  Why 0.20%: v1's whole gain over hand was 0.60% (DO) / 1.21% (FD); 0.20% is a third / a sixth of it. The HV3
  belief learning curve (+0.007 nat per 1.6x data, ~0.4% of loss) suggests 4-7x more data buys a few tenths of a
  percent; less than 0.2% would convert to < +1 point (G2) and is not worth games.
- G2 (expected effect, COMMON rule): E[points vs champion] = 2.5 x (Gnew - Gv1) / Gv1, G = relative win-xent gain over
  hand alone on the gate rows. Source: the whole v1 term was worth about +2.3 pts (HV2 test vs HV1 DO, +15.7 Elo) to
  +2.8 pts (FD: B7 belief alone 0.522, belief+term 0.551); linear scaling assumed (crude; the dev curve in k was
  non-monotone). Screen only if G1 passes and E >= +3 pts (450 pairs detect ~+3 pts). G1 pass with E < +3: report only.
- k: lambda_cal recomputed on the gate rows with the new model; k = lambda_cal (at most one other multiple, chosen on
  development deals only; none planned).
- Learning curve: nested game subsets of each training fold at ~500, ~2,000, all games (A), and all + extra (B).
- If G1 fails in a mode: stop that mode and report the learning curve.

## Step 1b: extraction (build/c1/extract_all.sh under cpu_lock, 30 workers, ~12 min; build/c1/rows/)
- DO aligned (exdo, b3-0) g3 3500-5499: 2,000 games, 591,822 rows (sha 8815c3ad); HV1-root (ex0) same rows (7d482914).
- FD aligned (exfd, B7 a01vote) j0 14400-17905: 3,506 games, 0 dropped, 1,050,032 rows (4787320a); HV1-root (aa420a73);
  HV1-root extra j0 9800-14399: 4,600 games, 1,357,896 rows (58919aa0).
- Model inputs: b3-0 5c6699b7, b3-1 584ea1ce, B7 net f2724a52 (= HV5 build/b7/runs/mixadj/net.bin).

## Step 2: offline gate (build/c1/gate_{do,fd}.json; 5-fold OOF by game; % = relative win cross-entropy)
Gain vs v1 on the same aligned rows (+ = better), and gain over hand alone (v1: DO 0.734 +-0.128, FD 0.640 +-0.079).
| mode | model | train games | risk xent OOF | vs v1 % (SE, lo95) | over hand % | lambda_cal |
| DO | v1-0-gbdt | (g1 500) | 0.21082 | - | 0.734 | 49.44 |
| DO | A gbdt | 400/fold | 0.20959 | +0.115 (0.084, -0.027) | 0.849 | 51.60 |
| DO | A gbdt | 1600 | 0.20605 | +0.313 (0.084, +0.172) | 1.045 | 63.81 |
| DO | A mlp | 1600 | 0.20702 | +0.394 (0.095, +0.234) | 1.125 | 66.26 |
| DO | B gbdt (HV1-root) | 1600 | 0.20620 | +0.314 (0.085, +0.173) | 1.046 | 63.75 |
| DO | B gbdt +extra | 1600+500 | 0.20587 | +0.295 (0.073, +0.174) | 1.027 | 63.86 |
| DO | B mlp +extra | 1600+500 | 0.20677 | +0.399 (0.092, +0.244) | 1.131 | 67.93 |
| FD | v1-1-gbdt | (g1 500) | 0.20403 | - | 0.640 | 44.41 |
| FD | A gbdt | 500 | 0.20353 | -0.055 (0.063, -0.163) | 0.586 | 43.57 |
| FD | A gbdt | 2000 | 0.20057 | +0.068 (0.039, +0.004) | 0.708 | 50.10 |
| FD | A gbdt | 2804 | 0.20008 | +0.098 (0.040, +0.032) | 0.738 | 51.55 |
| FD | A mlp | 2804 | 0.20127 | +0.217 (0.047, +0.140) | 0.856 | 55.15 |
| FD | B gbdt (HV1-root) | 2804 | 0.20044 | +0.048 (0.039, -0.016) | 0.688 | 49.05 |
| FD | B gbdt +extra | 2804+4600 | 0.19976 | +0.085 (0.036, +0.026) | 0.725 | 50.28 |
| FD | B mlp +extra | 2804+4600 | 0.20089 | +0.141 (0.042, +0.073) | 0.781 | 51.48 |
(DO 2000-game point not run: fewer than 2,500 gate games.)

Preregistered selection: kind by OOF risk xent -> gbdt in every recipe; recipe by win xent -> A in both modes
(DO 0.53430 vs 0.53440; FD 0.53859 vs 0.53866).
- FD: A-gbdt +0.098% < 0.20% -> G1 FAIL. Mode stopped (no player, no games).
- DO: A-gbdt +0.313%, lo95 +0.172 -> G1 PASS. G2: E = 2.5 x (1.045 - 0.734)/0.734 = +1.06 pts < +3 -> no screen
  (450 pairs would have ~10% power). Reported only.
- Not used for any decision: MLP has the better win xent in both modes despite worse risk xent (DO +0.39%, FD +0.22%;
  E = +1.3 / +0.8 pts). The risk target and win relevance diverge; HV2's kind rule picks by the former.
- Learning curve: over-hand gain FD 0.586 -> 0.708 -> 0.738 (500 -> 2000 -> 2804 games), 0.725 with 7,404 games
  (gbdt, HV1-root + extra): saturated at ~+0.1 pt above v1. DO 0.849 -> 1.045 (400 -> 1600). Risk xent keeps
  falling with data (FD 0.2035 -> 0.1998) but the win-relevant part does not.
- Note on k: both champions run 0.5 x lambda_cal (HV2 dev chose 0.5x in both modes; 1.0x scored 0.496 / 0.465).
  A swapped model would need k = 0.5 x its own lambda_cal (DO 0.5 x 63.81 = 31.9) to keep the champion's multiple.
- Also: v1's own gain over hand on the champions' aligned rows is about half its fitting-time value in FD
  (0.64% vs 1.21%) and similar in DO (0.73% vs 0.60%).

## Step 3: diagnosis, not a gate (tests/c1/ceiling.py; build/c1/ceiling_{do,fd}.json; recorded by controller d11826)
Same aligned rows, 5-fold OOF by game, scored with HV2's win logistic.
| mode | model | win xent | vs v1 % (SE, lo95) | over hand % |
| DO | hand only | 0.53994 | - | 0 |
| DO | v1 | 0.53598 | - | 0.734 |
| DO | risk head, big GBDT (63 leaves, 600 rounds) | 0.53384 | +0.398 (0.111, +0.217) | 1.129 |
| DO | direct win GBDT (same 37 features + hand) | 0.52913 | +1.277 (0.432, +0.552) | 2.002 |
| FD | hand only | 0.54260 | - | 0 |
| FD | v1 | 0.53912 | - | 0.640 |
| FD | risk head, big GBDT | 0.53818 | +0.175 (0.050, +0.091) | 0.814 |
| FD | direct win GBDT | 0.53113 | +1.482 (0.291, +0.995) | 2.113 |
- A bigger risk head does not fix it. Predicting the result directly from the same features roughly triples the
  information over hand (DO 2.0% vs 0.73%, FD 2.1% vs 0.64%). The flag-risk target is the bottleneck, not data or
  model size.
- Caveat: the direct model is a row-level predictor (side to move, both sides + hand), not a leaf term; using it in the
  search needs a leaf form (e.g. replace g(them)-g(us) by the direct model's logit minus hand) and its own scale k.
  Naive conversion with the C1 rule (2.5 pt x relative over-hand gain): DO +4.3, FD +5.8 pts, unverified.

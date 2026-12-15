# Ticket HV4 `hv4-expert-iteration`: a learned policy/value network guiding a belief-state search, built by expert iteration (brief format 2)

Curriculum: stages 2 and 3. Champions: HV1 (double-open) and HV3 (four-dark, HV1 + learned root belief). Since HV3, every
cheap lever has measured at most +4 points: hand-written leaf and root terms, extra search budget (judge everywhere 54.1% /
51.25%), reply-model and belief tweaks. The user asked for an architecture that scales with compute and iterations, aiming at
+8 points per generation and "100x" counted as a chain of generations with fixed anchors (decisions 2026-12-15). The controller
works this ticket directly; the lab record is in `archive/lab/README.md`. This brief is written before any match of this ticket.
CONTROLLER_PROVISIONED

## 依据

- HV3 root belief used as the four-dark belief input「struct Belief3 {」：`tests/hv3/belief.h:109`.
- HV1's selective search, the teacher's code path「struct Search {」：`tests/hv1/selective.h:56`.
- HV3's isolation test, to be reused for the network path「inline int isolation(const Hv3& player,int seed,int cases) {」：`tests/hv3/player.h:24`.
- Preregistered sequential test「BOUND = math.log((1 - 0.05) / 0.05)」：`tests/hv2/match.py:15`.

## 待测

- Whether a network trained from judge-labelled positions, then guiding a belief-state search, beats the champion of each mode at equal time on held-out families, and whether repeated rounds keep gaining.

## 设计选择

- Gate 0 (offline): a public reply network trained on actual self-play moves from public information only; it must raise the opponent's actual move in the top 2 clearly above the reply law's 44% (learned GBDT ranker: 47%).
- Labels: the judge (HV1 search at cap 8000, depth 10, width 3) keeps 8 moves to the final depth; policy targets are a softmax in win-probability space over same-depth moves only (raw scores showed 22.2% depth inversion); value target is the expected score (draws count half), blended with the judge's value about 12 plies later. CONTROLLER_PROVISIONED
- Encoding: own observation and belief Position only, viewer-rotated; revealed-flag flags, the no-progress counter and the side to move as globals; public-belief channels per square; static square features and exact combat odds in the policy head.
- Network: incremental accumulator (129 x 24 -> 128), value head, per-candidate policy head (~5.5 us per node measured).
- Search: our nodes guided by our network; opponent and four-dark partner nodes by the public reply network only; collisions stay public-outcome chance nodes; no sampled full layouts.

## 约束

- Red line 5 and C20: players receive only their own Observation; truth only as training labels from finished games and in diagnosis. Both the existing isolation test and a reverse test (swap only our own hidden pieces; the public network's output must not change) must pass before any match.
- C14 capture handling kept; C15 no strategy fusion.
- Red line 8: games, rows, weights and ledgers stay in `data/derived/`; training runs locally only. CONTROLLER_PROVISIONED
- Every run finishes within 60 minutes with a verdict; heavy runs use `tools/cpu_lock.py`. No product code changes.
- Screens use fresh development deal indices not used for training or early stopping; screens are never pooled with confirmations.

## 做什么

1. Gate 0: public reply network, offline.
2. Label and encoding v2, label audit (top target move equals the judge's move in 100% of positions).
3. Generation 0 training; C++/Python agreement < 1e-5; rotation equivariance; both isolation tests; end-to-end per-node time in the real search.
4. Network-guided search; equal-time screens vs the champions; one hand-checked gate before any automatic loop.

## 验收（预登记）

1. Isolation (both tests) passes in both modes; replay determinism identical.
2. Held-out test per mode on split 2, fresh indices from 4000, GSPRT elo0=0, elo1=+60, alpha=beta=0.05, looks every 8 deals, at most 200 deals, against that mode's champion at equal mean time per move (within 10%).
3. Fixed anchors (HV1, HV3, reduced-budget HV3) reported at every gate.
4. Ticket Fast and full checks exit 0.

## 结构变化（行为票）

- None in the core; HV4 is a test-tree player.

## 门的盲区

- One opponent family (HV1/HV3) and the human-layout library; self-chosen layouts reported separately.
- Promotion follows the 3% rule (decisions 2026-12-14); the aim is +8 points.

## 范围

`tests/hv4`, `tests/verify/hv4-expert-iteration.py`, `docs/REPORTS/hv4.md`, `docs/TICKET_HV4.md`, `ops/tasks/hv4-expert-iteration.json`.

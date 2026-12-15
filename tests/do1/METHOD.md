# DO1 double-open feasibility, pilot and sequential screens

The v2 referee owns layouts and calls `observe(..., AllyAndPublic)` for each seat. Private model inputs consist of these observations, observed endpoints and public outcomes. The first-party simulator CLI excludes this visibility for v3. This test-only table calls native `PrivatePlayers` directly with the double-open observation and applies `dark_proof::pick` with the public live ledger and unmodified practice limits. No simulator, default visibility or product player is changed.

## Freeze before scoring

- Use `plan.json` with product V5 values. Select library deals with `v5::deal`, no layout substitutions, four distinct row indices within a deal. Reserve the union of the 50 probe seeds and the entire 200-deal screen before constructing **one** library prior. Remove every matching C3 seat-local template including its reflection. Retain the native orientation of each remaining row for slot counts. The smoothing is the common C3 fold value. The prior cannot signal which single deal is in progress.
- At the root use `constrain_rank_inventory` then `seat_posterior`, without behaviour evidence. Rebuild both the player posterior and a separate all-public posterior. The latter masks even friendly identities unless a flag is publicly revealed. The practice engine retains its frozen built-in heuristics. The pilot uses B alone.
- Generate both regular and engineer routes through core. Our side maximizes. For enemy actions use a softmax of expected material swing on **public** attacker and target rows, with a flag gain of twice V5 threat, multiplied by the probability the enemy mover can take the route. Quiet actions have zero tactical score. Feasibility mass comes from the searching seat's posterior, while the tactical policy never sees its private target ranks.
- Distribute contact mass over the six BD1 classes via core combat. Pool classes that have the same observable result, flag retirement and marshal reveals before choosing another move. Condition the surviving row separately for the player and the public. Split a new enemy flag reveal by remaining HQ mass, pin the flag and exclude a dead marshal. Use core `step` with explicit endpoints and the upper mobility support for other hidden pieces. This can postpone a hypothetical skip or exhaustion when every possibly mobile piece is in fact immobile. No move choice or value uses an assigned hidden board. Only actual games use the referee's exact settlement.
- The depth-two model keeps branch marginals. When a survivor's support narrows or the flag is revealed, apply the existing rank-inventory matching algorithm to living pieces, reserving the flag for a live HQ. Do this separately for private and public distributions. Root loss constraints remain in the marginals. Simulated off-board slots accept all non-flag ranks. The joint posterior is rebuilt only on real turns.
- V5 expected material, probability-weighted nearest flag features, legal immediate flag pressure and a penalty for commander loss exposing a flag score ongoing positions. Terminal scores come from V5. Extend by one recapture ply on a surviving contact target, allowing stand pat. Charge each resulting chance child, including extension and iteration work. Use the deepest completed iteration. Clear the table between decisions and key entries on occupancy, clocks, flags, depth and both sets of rank probabilities.
- Probe every eighth ply from the opening up to ten positions per native gatekeeper self-play deal, stopping at exactly 200 roots. Compare to zero ongoing leaf on the same roots and work, and include posterior construction in D1 time. The timeout guard is external to search. Abort on a D1 move above two seconds. Run only after isolation and branch controls pass.

## Sequential estimate

The candidate plays both team seats. The second game retains deal and first seat and swaps the two teams. Each pair contributes one observation x, its mean team score. With p(E) = 1/(1+10^(-E/400)), accumulate x log(2p(60)) + (1-x) log(2(1-p(60))). Check after every deal against ±log(19), including boundary hits. This is a fractional Bernoulli screen for the mean, with bounded deal scores. Keep truncations in the denominator and bound them by zero and one. Forecast the length of a fresh screen by propagating the empirical distribution of quarter-point deal scores to absorption or 200 deals. The forecast treats the pilot histogram as fixed. It is not an interval or a formal result. The original pilot runner stops after 20 deals.

## Pilot commands

The default verifier checks the recorded aggregate and source fingerprints and rebuilds the native isolation and branch tests. The probe and pilot commands create fresh measurements. The pilot repeats the probe and requires it to pass before starting any matches. Four native processes play five fixed pairs each. Only the aggregates in `build/do1/summary.json` qualify for the receipt. The local JSONL file is keyed by seed, pair and leg.

```powershell
python tools/cpu_lock.py -- python -B tests/verify/do1-belief-search.py
python tools/cpu_lock.py -- python -B tests/verify/do1-belief-search.py --stage probe
python tools/cpu_lock.py -- python -B tests/verify/do1-belief-search.py --stage pilot
```

## 小试复跑与外推

原因 主要分层是先失旗的一方。对手先失旗的 30 局里 D1 赢 29 局，D1 先失旗的 9 局里只赢 4 局，另有 1 局双方均未失旗而对手两席耗尽。D1 共失 19 旗，对手失 62 旗。D1 先手 18/20 胜，后手 16/20 胜。这里是结果关联，尚未分离叶值、对手策略和信念各自的因果贡献。按 `plan.json` 原生发牌和同队编号可在本机复跑下列终局前一手，表中不含布局或暗子。

| 发牌种子 | D1 队 | 终局手数 | 公开结算 |
| --- | --- | --- | --- |
| 73130001 | 0 | 150 | 对手先失旗，D1 未失旗胜 |
| 73130004 | 0 | 125 | D1 先失旗，另一个席耗尽，负 |
| 73130014 | 0 | 288 | 对手先失旗，D1 随后失两旗，负 |

- 探针进入证据为隔离通过。首 20 副守门方自弈从第 0 手每隔 8 手取一根，每副 10 根。固定上限 65,536 节点、深度 2、回吃 1 层。200/200 搜完两层，平均 7,958.7 节点，最大 23,520，延伸 99,527 个节点。同根同工作量零叶对照改着 185/200。D1 含信念构造平均 82.89 ms，最大 270.82 ms，低于两秒。守门方 1,460 手平均 4.06 ms。
- 小试进入证据为最终程序重跑上述探针通过。73130001–73130020，每副两局同布局同先手换队，候选包办同队两席。按队 0 到队 1 的转移为胜转胜 14、胜转负 3、负转胜 3，其余 0。每副均分取 1 的有 14 副，取 0.5 的有 6 副。20 副累计对数似然比 +2.121，边界 ±2.944，0 对 +60 Elo，α 和 β 各 0.05。得分折算 +301 Elo，仅本小试对手口径。按副有放回抽 20 副的百分位区间为 75%–95%（双胜副数服从二项分布，n=20、p=0.70），不作序贯验收。
- 按实测频数对每副四分之一分单位做吸收递推，从头计平均 28.56 副，中位 28 副。若把双胜比例改为 50% 或 90%，其余均为各胜一局，平均分别为 42.23 或 21.30 副。样本未见双负，经验预测严重低估反向风险，不把预测概率当作把握度。上限仍为 200 副。

## 2026-12-13 controller ruling and entry conditions

Use the accepted pilot at `336e02d` unchanged. The new driver checks the pinned source, plan, assets and exact pilot journal SHA-256. It replays all 20 pairs with the original scoring code, checking identities, seated teams, completed plies and the absence of a boundary. Continue B from index 20 with the same `do1::game`, `v5::deal`, prior, settings and seeds. The two gatekeeper screens each have cap 200. Only an accepted B permits L. Only a completed L permits the direct screen, with **B as the scored side**, L as the opponent, cap 150. All three use 0/+60 Elo with α = β = 0.05 and a single observation per deal. A lower boundary rejects the +60 alternative for the scored side. It does not establish superiority of the other side.

The driver can play up to four pairs in parallel, one game per process. Before dispatch it computes the earliest possible crossing for a streak of all wins or all losses, including the current bounds on truncations. It sends no pair beyond that look. It records each pair in order and replays every look on restart, rejecting any pair after a decision. A block yields the CPU lock after a batch at 800 seconds if necessary. Restart the same command with the existing append-only ledger. Use the lock log for cumulative compute. Time per move covers policy, posterior, candidate predictions and search on that thread, excluding referee updates, prefix maintenance, compilation and startup. Parallelism and position mixes vary. The direct comparison gives each decision the same 65,536-node ceiling, two plies and one recapture extension. Realized node counts can differ.

### Prior and fingerprints

The pilot reserved all 200 B and 50 probe deals before estimating the prior. Keep its single training split (831 rows in, 784 out across 763 held-out reflection families). For L start at seed 73140001 and for B versus L at 73160001. In each range of 20,000 candidate seeds take the first 200 or 150 deals respectively with **all four** layouts in the original held-out families. Test membership before play, never select by game outcome. Use the product dealer including redraws, verify all four returned rows, then play only through the first boundary or cap. These are fresh seeds from the reserved families, not new families or an unrestricted sample of the library. The ranges also avoid BD3's 62026001–62026300 evaluation seeds.

Load the two BD3 headers from the merged tree or the pinned integration commit 18d0b80. Check their normalized SHA-256 values and the full SHA-256 of the local frozen weights before compilation. The prior hash covers the decimal smoothing value followed by 300 slot counts separated by commas. Follow BD3's `native_check.package_hashes` order for the code hash. Hash the concatenated hex code and prior digests for B, then the hex B and weight digests for L. The DO1 prior differs from BD3's evaluation prior. The package stamps are tied to the DO1 split. The weights and per-game journals remain local.

### Prediction and isolation

Keep a BD3 history from ply zero per viewer. Apply public route and outcome evidence after each real move, including the pilot's survival evidence for a still-live HQ. Call the same double-open `BeliefPackage::predict` with a null model for B and the frozen shrunk model for L. Do this once per proposed root contact before its result is known, reusing the predictions across iterations. A quiet root has no announced contact and retains the pilot posterior. Simulated descendants use the pilot's branch conditioning and public opponent policy without further learned queries.

For B the adapter checks exact rank and combat parity with the original posterior on every proposed contact. For L take the predicted rows, use the HQ head to allocate uncertain flag mass and preserve relative non-flag odds. For the target, the known attacker partitions ranks by combat class. Match the independent attack head by rescaling class mass, preserving relative rank odds inside each class. This gives the attack head priority on the target if the heads disagree. The resulting marginals need not obey a full joint posterior. Never change rank support or the public opponent policy. The B gatekeeper continuation stays on the original implementation.

Before play, each learned driver repeats 16 synthetic observation-prefix controls across four seats. Swap hidden enemies while holding a common quiet prefix fixed. Compare moves, values, depths, extensions and nodes across the swap and a repeat. Also compare the B adapter with the original search and check that zeroing the L leaf preserves work. A value change against B can demonstrate active predictions without establishing that a move changed.

### Local screen commands

The default pilot verifier remains frozen because its bytes are part of the accepted pilot source hash. The second verifier rebuilds the adapter and native controls, checks the aggregate certificates, and also replays all looks if all three local results are available. The original measuring worktree is required to continue the exact pilot ledger or regenerate the aggregates. The verification commands do not start games.

```powershell
python tools/cpu_lock.py -- python -B tests/verify/do1-belief-search.py
python tools/cpu_lock.py -- python -B tests/do1/screen/verify.py
```

Original run order, from the accepted pilot ledger and local weights:

```powershell
python tools/cpu_lock.py -- python -B tests/do1/screen/runner.py
python tools/cpu_lock.py -- python -B tests/do1/screen/packages.py test
python tools/cpu_lock.py -- python -B tests/do1/screen/packages.py L
python tools/cpu_lock.py -- python -B tests/do1/screen/packages.py BL
python tools/cpu_lock.py -- python -B tests/do1/screen/verify.py --collect
```

In `screen/evidence.json`, arrays are in scored-side/opponent order. The historical timer keys `d1` and `gate` refer to those two sides respectively, including B and L in the direct match. WDL arrays append truncations after losses. Transitions are team 0 to team 1 for the scored side. First flag labels 0 and 1 indicate the scored side and the opponent, −1 means neither. Active counts refer to moves with at least one candidate contact. Queries count those candidates before the result. The B continuation uses the original unconditional package and has no such counters.

### 正式筛选复跑位置

在本机工作树根目录，按下表向已编译的驱动标准输入传入从零计的副号和计分队号。驱动先重做隔离检查，再从发牌运行至终局。可在终局前一手核对公开结果。单独回放不写入序贯记录。

| 驱动与参数 | 输入 | 发牌种子 | 计分方 | 公开结算 |
| --- | --- | --- | --- | --- |
| `build/do1/continue.exe` | `20 0` | 73130021 | B | 练习引擎先失旗，115 手 B 胜 |
| `build/do1/match.exe L` | `1 0` | 73140044 | L | L 先失旗，132 手 L 负 |
| `build/do1/match.exe BL` | `2 1` | 73160033 | B | L 先失旗，81 手 B 胜 |

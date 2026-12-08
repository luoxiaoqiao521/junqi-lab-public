# 票 J2 `search-player`：只用公开信息采样隐藏世界 + 战术搜索的四暗棋手

用户 2026-12-07 裁定：判断台为主尺子，搜索棋手为下一跳级点。背景只读：`docs/PLAN_EFFICIENCY.md`、`docs/REPORTS/j1-judgment-bench.md`、
`docs/REPORTS/bb-behaviour-likelihood.md`、`docs/REPORTS/s0-tactical-search.md`、`docs/COMPLEXITY_RULES.md`。

## 依据（主控于 main e033c57 逐条读码核对；不符即停）
- **禁用** `sim/draw_branch.h::draw_worlds`：以真值 `worlds{at}` 为种子并在真实开局布局上换子，属诊断工具；任何棋手调用即违反红线 5。
- 公开验证：`belief/public_history.h` 的 `check_candidate(const Observation& view, const OpeningMarks& actor, const int8_t (&sampled_ranks)[kNodes], unsigned budget)` 返回 `CaptureCompatibility`（矛盾／相容／未决），转发至 `belief/capture_ledger.h:180`。
- 后验：`belief/seat_posterior.h` 的 `seat_posterior(view, marks, seat, prior)`；`result.unknown <= 8` 时精确子集 DP（约第 260 行），否则投影近似或匹配回退（`used_matching_fallback`）。
  BB：`belief/behaviour.h` 的 `BehaviourEvidence::condition(node,row)` 乘入独立行。
- 由观察建局面：`sim/visible_terminal.h` 的 `visible_terminal_board(const Observation&)`：全部军衔已知时返回 `State`，有 `Unknown` 即返回空。
- 搜索：`sim/tactical_search.h` 的 `analyze(root, rules, Limits)`；`Limits` 须具名赋值（`l.depth=…; l.nodes=…`，首字段是 depth）；`Analysis.value` 为 +1／−1／0，另有 `depth`、`move`、`budget_exhausted`。
- 选着接口：`sim/decision.h` 的 `simulation_policy(name)` 与 `game_scorer(view,rules,policy,history,prior)`。**分工已与另一主控会话约定**：本票只在 `decision.h` 加策略注册与一个 hook（约 5–10 行）；`DecisionScorer::choose/candidates` 的选着逻辑归 R2b，不得改。

## 做什么
1. **采样器（`belief/` 新文件）**：对当前视角下每个有暗子的席位（含搭档，四暗 `ally_visibility=none`），从 K1 联合后验 × BB 行为权重逐子顺序采样军衔，已耗尽军衔即时剔除；
   用 `check_candidate` 拒绝矛盾样本；种子确定；返回 K 个相容世界（K、拒绝上限写入配置并预登记）。只读 `Observation`、`OpeningMarks`、公开历史。
2. **建局面（`sim/` 新文件 `sim/search_player.h`）**：把采样军衔填入观察副本的 `Unknown` 处，经 `visible_terminal_board` 得到假设 `State`。
   先证明其对搜索充分：在全明局面上，"由观察重建的 State"与"真值 State"的 `analyze` 结果逐字段一致；不一致须补字段并说明，不得绕过。
3. **棋手**：新策略名 `flag-route-search`，在 `flag-route-belief` 之上只在战术节点启用（定义：任一采样世界中 TS 在快筛预算内得非零值，或存在可接触敌旗/被接触己旗）。
   对候选着在 K 个世界上分别 `analyze` 其后继，按世界平均值选着；平分按原评分。非战术节点行为与 `flag-route-belief` 逐字节一致。
4. 预算：每次决策的总节点上限与 K 固定预登记；报告 P50／P95／P99 时延（练习建议目标每手 ≤2 秒）。

## 验收（预登记）
- **隔离**：换隐藏真值 16/16 输出一致，含阳性对照 16/16；另加"采样器从不读取真值"的静态与运行时检查。
- **充分性**：§2 的全明一致性在 J1 战术根全集上 100%。
- **判断台（主门槛）**：在 J1 封存根上（T1 根为主结果，人谱根单列），`flag-route-search` 对 `flag-route-belief` 的战术失误率（错过可证胜 + 走入可证负）下降，按布局族 bootstrap 95% 区间在 0 以下。
- **棋力（报告，不设本票门）**：v3 迭代面板两档各 79 块，用 `tools/sprt.py` 报告序贯判定与固定口径结论（晋升口径未改，仍以固定块数为准）。
- 冻结门禁 11/11；全量 check 带票退出 0；`flag-route-belief` 等现役棋手逐字节不变；棘轮声明增量（策略名 +1）。
- 不过判断台门槛即停：说明战术节点搜索在公开采样下不足以改善判断（可能是采样质量或预算），汇报即可，不得调参救门。

## 纪律
长作业经 `tools/run_job.py`；重算一律 `python tools/cpu_lock.py -- <命令>`；人谱原谱、昵称、文件名不进日志、回执与对话。

### J2 运行前登记

- 每次决策 K=4，至多 12 次构造，单次公开碰撞证明至多 2,048 个节点。只有相容样本进入搜索。未决和矛盾均丢弃，凑不齐 K 则沿用原棋手。有全明观察时唯一世界直接使用。
- 每世界快筛深度 3，预算 4,000 节点。每次决策 TS 总预算 160,000 节点，扣除实际快筛用量后在候选着与世界的笛卡尔积上均分，后继深度 5。未决计 0。博弈值和按同一视角求和，平分比较原评分，再沿用原随机破平分。
- 采样使用当前 RNG 状态派生的独立流，盐为 20261208，取样不消耗实选随机流。K1 至多 8 枚暗子时逐步用已钉军衔重算条件行。其余以联合后验的边际为权重，每一步由库存匹配剔除无法完成的军衔。行为权重在 K1 独立行乘一次。
- BB 使用不晚于当前根的最近拟合检查点，首个检查点前使用第一张表。判断台人谱使用布局族对应的折外权重，T1 和整局使用冻结全量表。所选预算和 BB 权重由显式本地配置载入。
- 判断台同根复用 J1 两项机会分母，综合差值取两项失误率之和的候选减基线。在冻结布局族上有放回重抽 2,000 次，使用种子 20261207 和双侧 95% 区间。人谱单列，T1 两档合并为主结果。先判此门，再开棋力面板。区间未全低于零即停止。
- 复杂度计划最多新增 270 行产品代码与 1 个策略名，用于公开采样、战术选择和接入。打包、规则与现役策略评分沿用原路径。

## 范围
允许 `belief/world_sampler.h`、`sim/search_player.h`、`sim/decision.h`（仅注册与 hook）、`tests/j2/`、`tools/build_targets/j2_search_player.target`、`docs/REPORTS/`、`docs/TICKET_J2.md`、`ops/tasks/j2-search-player.json`。
回执 `docs/REPORTS/j2-search-player.md`，格式 R。

本地原生构建后依序运行 `tests/j2/verify.py fixtures`、`tests/j2/verify.py study`。两者均经共用 CPU 锁调用 `python`。判断台先逐字段验全明重建，再验现役臂重演及候选臂。确定性结果用作业运行器封存，墙钟时延单记。判断台通过后可运行 `tests/j2/panel.py`。带票全量检查后以 `tests/j2/verify.py frozen` 复验冻结门禁。

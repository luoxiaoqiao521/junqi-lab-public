# 票 FX `fx-v3-full-proof`：第一阶段（四人全明）——可证强制胜接在 v3 核心上（票书格式 2）

课程阶段：第一阶段，四人全明。V3M 测得 v3 核心在全明下也会错过可证强制胜：2～3 与 4～5 裁判手两级各只找到 34/50（68%）。FV 已证明在 T1 上接证明钩子有效；本票把全明证明钩子接到 v3 核心上，量改前改后与对局收益。窄钩子，先用分歧点评估器，再做简短整局检查（VF 后的规则：核心改动须整局检验）。

## 依据

- V3M 结论「前两级均为 34／50，值得另票验证」：`docs/REPORTS/v3m-full-error-map.md:7`。
- 证明策略在全明下被私有棋手准入排除「(visibility==IdentityVisibility::OwnAndPublic || (visibility==IdentityVisibility::AllIdentities && !proof))」：`sim/main.cpp:71`；四暗的证明覆盖在 v3 选着之后「if (proof && chosen) m=dark_proof::pick(observation,*history,rules,*proof).move.value_or(m);」：`sim/main.cpp:81`。
- 原生打印 证明策略在全明下从命令行到选着的调用链（命令与结果）：`build/fx/call-path.txt`。
- 全明证明器的提速开关（FP，缺省关闭）「bool reuse_table=false, binary_first=false, better_order=false, forcing_first=false;」：`sim/tactical_search.h:14`。
- v3 移植会话的预算参数固定为 1000「players_[seat]=make_private_session({seat,rules,order,1000});」：`sim/private_player.h:19`。
- 四席两队，对家同队「return seat & 1;」：`core/types.h:25`。
- 顺时针档「"turn.order": "cw",」：`config/ruleset-selfplay-cw.json:25`。

## 待测

- 全明下证明钩子在 v3 对局中的出手率、耗时（P50/P99/最大）：第 1 步测，先测基线（不开 FP 开关与开 `forcing_first` 两种）再定预算。
- 题库第 1、2 级改后正确率：第 1 步测。

## 设计选择

- 全明下用全明证明器（`sim/tactical_search.h`，深 5、25 万节点，可开 FP 的 `forcing_first`），先让 v3 会话选着、再按证明覆盖（与 DP 相同的接法，已证会话保持同步）；四暗下仍用 DP 的观察闭合证明器，行为不变。
- 不新增策略名：`v3-native-proof` 在全明模式下启用全明证明器；准入放宽只针对全明＋证明策略。
- 效果：窄钩子按分歧点数过门（至少 100 点），续局阵容为 v3 移植与 `heuristic-3-all`（v3 续局确定、重复无益，K 只对 heuristic-3-all 阵容有意义）；另做整局配对（被测席 v3-native-proof 对 v3-native，另三席 v3-native，全明，至少 80 块）。

## 小规模试验

我们要的结论：证明钩子能否让 v3 核心在全明下变强、强多少。δ=4 个百分点；"明确"＝95% 区间不跨 0，或整体在 ±δ/2 内。第 1 步 15 分钟内测出手率、分歧点产出速度与时延；分歧点不足以在 40 分钟内到 100 个即停票汇报。

## 约束

须守 C14（证明钩子例外）、C15、C16、C20（全明下观察即全盘）。C01、C04、C05、C06、C07、C08、C11 约束 `sim/decision.h` 的评分：本票不改评分与策略表，只在 `sim/main.cpp` 放宽准入并选择证明器。不改 `private/`；练习台缺省（四暗）不变；黄金日志、C1 逐字节不变。

## 做什么

1. 准入放宽与证明器选择（全明用全明证明器）；全明冒烟；四暗逐着不变复验。
2. 题库改后正确率；出手率与时延。
3. 分歧点评估（≥100 点）与整局配对。
4. 回执写台账格式（P14）。

## 验收（预登记）
1. 四暗下 `v3-native-proof` 逐着不变（新种子 10 局）；全明冒烟正常。
2. 题库第 1、2 级改后正确率 100%（可证题）。
3. 分歧点与整局配对结果明确，两阵容分别报告。
4. 带票 Fast 与全量检查退出 0。未通过须写复盘。

## 结构变化
- 关键席：证明按实际轮序覆盖全部他席；整局配对四席轮换。
- 淘汰席、碰撞／吃子／亮旗：全明下碰撞确定，不亮旗档。
- 缓存冷／热：证明器置换表冷热各测一次，选着一致。

## 门的盲区
- 分歧点：测单次替换；整局配对补核心层面的效果。
- 题库：抓住漏掉的短线强制胜；抓不住视界之外的失误。

## 范围
`sim/main.cpp`（只放宽全明＋证明策略的准入并选择全明证明器）、`tests/fx`、`tests/verify/fx-v3-full-proof.py`、`config/fx-v3-full-proof.json`、`docs/TICKET_FX.md`、`docs/REPORTS/fx-v3-full-proof.md`、`ops/tasks/fx-v3-full-proof.json`。
重算经 `python tools/cpu_lock.py -- <命令>`。

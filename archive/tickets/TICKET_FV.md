# 票 FV `fv-full-proof-hook`：第一阶段（四人全明）——可证强制胜接在 T1 上（票书格式 2）

用户 2026-12-11 重申课程顺序：先四人全明，再双明，再四暗，最后一对一（`docs/PLAN_CURRICULUM.md` 的 F1 → F2 → J2）。全明下没有暗子，全明证明器的结论就是对局中的真结论，不涉及 C15。EG 已测得 T1 在全明下常错过可证强制胜；本票把证明器接在 T1 上，量改前改后与对局收益。

## 依据

- EG 改前表：2～3 裁判手可证胜 T1 找到「| 1 | 32／50 | 50.14%～75.86% | 370／19,226 |」，4～5 手「| 2 | 22／50 | 31.16%～57.69% | 100／19,226 |」：`archive/reports/eg-endgame-ladder.md:10-11`。
- 全明证明器的预算参数「int depth=8;」「uint64_t nodes=250000;」：`sim/tactical_search.h:9-10`。
- 现役选着链先取一手可证胜「if (const auto win=provable_team_win(view,rules,evidence)) { selected=*win; return true; }」：`sim/decision.h:178`。
- 全明观察让各席看到全部身份「"ally_visibility": "all",」：`config/observation-full.json:4`；全明对局入口「if (command=="simulate-full") visibility=jq::IdentityVisibility::AllIdentities;」：`sim/main.cpp:478`；双明入口已存在「if (command=="simulate-dual") visibility=jq::IdentityVisibility::AllyAndPublic;」：`sim/main.cpp:477`。
- C14 的证明钩子例外「Exception (2026-12-11, EG): a proof-only hook that chooses only on an independently verified forced win or an exact oracle value」：`ops/constraints.json:158`。
- 原生打印 新策略从命令行到选着的调用链（命令与结果）：`build/fv/call-path.txt`。策略名在 `sim/decision.h:37` 解析，`sim/main.cpp:78` 调用 T1 的选着链，一手可证胜在 `sim/decision.h:178`。
- 四席两队，对家同队「return seat & 1;」：`core/types.h:25`。
- 顺时针档「"turn.order": "cw",」：`config/ruleset-selfplay-cw.json:25`。

## 待测

- 钩子在全明对局中的出手率（改变 T1 选着的决策占比与出手局占比）：第 1 步测；证明钩子按"分歧点数"过门（至少 100 个分歧点），不按决策占比。
- 证明器在全明自然对局中的耗时与未决比例（EG 测得 4～5 手级有大量根耗尽预算）：第 1 步测 25 万节点下的 P50/P99。

## 设计选择

- 新增可选策略 `flag-route-belief-proof`：只在全明（观察中无暗子）时，在一手可证胜之后、候选与评分之前调用证明器（深 5、25 万节点）；证出本队强制胜则走证明线首着并独立验算，否则与 T1 完全相同。四暗与双明时完全不出手。
- 效果用分歧点评估器在全明下测：对照臂 T1，续局阵容为原生 T1 与 `heuristic-3-all` 各半（只用 T1 续局会偏向 T1 自己的风格）。
- 第一阶段的门（本票只负责其中一项）：全明可证强制胜第 1、2 级正确率在信息允许的题上达 100%，且对局收益明确为正。

## 小规模试验

我们要的结论：证明钩子能否让 T1 在四人全明对局中变强、强多少。δ=4 个百分点；"明确"＝分歧点 95% 区间不跨 0，或整体在 ±δ/2 内。第 1 步 15 分钟内量出手率、分歧点产出速度与耗时；分歧点不足以在 40 分钟内凑到 100 个即停票汇报。

## 主控裁定（2026-12-11，第 0 步问题卡后）

- "只在全明时出手"不能从观察判断：全部身份已公开的四暗或双明局面，观察与全明相同，但搭档未必知道我方暗子（四暗）。改为显式传入对局可见性模式：授权 `sim/main.cpp` 把 `simulate-full` 设定的可见性（`sim/main.cpp:476-478`）传到选着；钩子只在模式为全部身份可见时出手，其余模式与 T1 逐着一致。
- 工人已证钩子有用武之地：合成局中证明器用 625 节点证出两手胜，首着与 T1 在 34/64 个种子下不同。

## 约束

须守 C14（证明钩子例外）、C16、C20（全明下观察即全盘，逐着结论合法）。C01、C04、C05、C06、C07、C08、C11 约束 `sim/decision.h` 的评分与应着建模：本票只在全明分支加证明钩子与策略名，不改评分；证明器覆盖全部他席应着，符合 C11。不改 `private/`；缺省棋手不变。

## 做什么

1. 新策略与钩子（全明限定）；EG 题库上测改后正确率（第 1、2 级）。
2. 第 1 步：全明自对弈测出手率、耗时、分歧点产出速度。
3. 效果：分歧点评估器，至少 100 个分歧点（新布局），两种续局阵容分别报告。
4. 回执写台账格式（P9）。

## 验收（预登记）
1. 新策略在四暗与双明下与 T1 逐着一致；全明下不出手时逐着一致；黄金日志、C1 逐字节不变。
2. EG 题库第 1、2 级改后正确率 100%（可证题）。
3. 效果明确（区间不跨 0，或在 ±2 个百分点内），两种续局阵容都报告。
4. 带票 Fast 与全量检查退出 0。未通过须写复盘。

## 结构变化
- 关键席：证明器按实际轮序覆盖敌方下家、对家搭档、敌方上家；全明下搭档的着由证明器按同队取大，不涉及暗子。
- 淘汰席：按 `next_seat` 跳过。
- 碰撞／吃子／亮旗：全明下碰撞确定。
- 缓存冷／热：证明器置换表冷热各测一次，选着一致。

## 门的盲区
- 正确率：抓住漏掉的可证胜；抓不住证明视界之外的失误（由 MR 全明失误地图覆盖）。
- 效果检查：测单次替换的收益；整局累计效应另需确认。

## 范围
`sim/decision.h`（只加全明证明钩子与策略名）、`sim/main.cpp`（只传入可见性模式）、`tests/fv`、`tests/verify/fv-full-proof-hook.py`、`config/fv-full-proof-hook.json`、`docs/TICKET_FV.md`、`docs/REPORTS/fv-full-proof-hook.md`、`ops/tasks/fv-full-proof-hook.json`。
重算经 `python tools/cpu_lock.py -- <命令>`；DP 确认与 MR 可能占锁，排队即可。

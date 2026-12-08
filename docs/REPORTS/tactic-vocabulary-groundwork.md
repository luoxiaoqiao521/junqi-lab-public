# 让训练器理解着法与阵型的变化：战术词汇表的地基规划

2026-11-26，只读核查基线 `91e4f92`（分支 `codex/junqi-defense-script-terminal`）。本文是规划，不是实验回执：没有改代码、没有训练、没有改 [唯一续跑入口](../../ops/CONTINUE.md)。所引数字均来自已有回执，未重新复算。

> **2026-12-06 修订（用户已批准纳入版本控制）。** 本文原为未跟踪草案，现正式入库。
> 第 6 节的串行顺序按 [决策审计与架构修正](decision-audit-and-architecture-correction.md) 的实测重排为
> **belief → L1 → L2 → L3 → L4 → L5**：L2 谓词的前提判定几乎都要读相容军衔掩码
> （「敌援能否先到」「这个旗口守军会不会是雷」），所以信念层必须先于 L1/L2，
> 否则谓词只能退化成几何条件，重复 `strategy/flag_objective.h` 现有的毛病。
> `belief/` 已于票 C1（提交 `9f9ddbe`）建成，本文第 4 节「L1 的正确做法是抽壳收口」这一判断已被 C1 执行并验证。
> 第 7 节「需要用户决定」中的「插队与否」与「纳入版本控制」两项已由用户于 2026-12-06 裁定；
> 「模型写谓词」与「首批谓词优先级」仍未裁定。
> 现役票序见 [CONTINUE](../../ops/CONTINUE.md)：C2（棋手接入硬层）→ C3（人谱先验校准）→ 之后才排 L1。

## 1. 我们以前怎样拆裁判

| 层 | 现役入口 | 拆分要点 |
| --- | --- | --- |
| 规则核心 | [state.h](../../core/state.h)、[rules.h](../../core/rules.h)、[moves.h](../../core/moves.h)、[board.cpp](../../core/board.cpp) | 129 点拓扑、`legal_moves`、`step`、`apply_checked`/`restore`、碰撞 `resolve`。走法生成器以 `View` 为模板参数，同一份代码可吃 `State` 或 `Observation`。规则差异放 `Rules` 配置，不分叉代码。 |
| 观察投影 | [filter.h](../../observe/filter.h) | `observe(State, viewer, visibility)`；四暗/双明/全明只是 `IdentityVisibility` 不同。 |
| 决策边界 | [seat_episode.h](../../sim/seat_episode.h) | `SeatDecision` 只带本席观察和有序合法着；`advance_to_seat` 处理自动顺延。 |
| 结算 | [settlement.h](../../sim/settlement.h)、[flag-practice.md](flag-practice.md#裁判的三个判定) | 三个判定：有无合法着（顺延）→ 本席是否出局（夺旗/可动子耗尽）→ 同手怎样结算（团队终局、未决截断、70 静步）。 |
| 依赖方向 | [ENGINEERING_RULES.md](../ENGINEERING_RULES.md) | `core → referee/observe → belief → strategy → app`；strategy 不得引用 referee，作为信息隔离的编译期保证。 |
| 实验接口 | [offline-defense-script-probe.md](offline-defense-script-probe.md)、[terminal-defense-script-probe.md](terminal-defense-script-probe.md) | 第 734–739 轮建成的“窄指令 + 冻结实验”：固定 JSON 请求 `assess-defense`，由原生裁判复播、核对合法性、施加一着，再做短窗或团队终局续算；六类无效请求拒绝。 |

这套拆法的核心是**一个裁判、多种投影、一个决策点合同**。后面所有设计都应挂在这三个接缝上，不另造规则。

## 2. 训练卡在哪里（来自 500–739 轮回执）

1. **候选覆盖**：好手经常不在 4/6 着名单里（[提名复用](dark-asset-inheritance.md)、[护旗脚本](offline-defense-script-probe.md)：五手建议全在基线四着之外）。
2. **表示别名**：5 维 `short-v1` 和 41/44 维学生都表达不了“对手应手以后，谁还能到场”（[书例训练](book-to-junqi-training.md)）。同差向量不能翻转排序（[条件战术合同](conditional-tactics-contract.md)）。
3. **局部 ≠ 团队**：同一公开请求，原盘 +25.00 点，定向相容盘 −2.08 点（[终局对照](terminal-defense-script-probe.md)）。短窗保旗、开路、首退都不能直接当奖励。
4. **标签稀疏与偏置**：大量规则和局（试跑中 95.7%）；242 个配对决策里只有 1 负。
5. **续走能力**：弱续走者会把好铺垫判差；搭档转移常翻转收益（[陌生搭档](dark-partner-transfer-and-coordination.md)）。

多数学习臂的区间跨零。继续在同一名单、同一特征上调权重，收益空间有限。缺的是一层**训练器能说出“这一手改变了什么”的词汇**。

## 3. 借 Factorio 学习环境的什么、不借什么

[Factorio Learning Environment](https://arxiv.org/abs/2503.09617)（独立研究团队，并非 Anthropic 官方项目；Claude 在其评测里表现靠前）的做法：智能体写 Python 程序调用一组有类型的游戏工具，由游戏服经 RCON 执行，返回输出和报错；命名空间跨步保留，相当于技能库；分固定任务（lab-play）与开放任务（open-play）。论文同时报告模型**空间推理弱、错误分析弱**。

| 可借 | 军棋对应 |
| --- | --- |
| 动作空间是“对有类型 API 的程序” | 研究员/模型写的是**战术谓词与组合**，由 C++ 裁判执行；Python 不复写规则。 |
| 执行器报错、拒绝越权 | 现有 fail-closed 请求校验，扩展到每个新动词。 |
| 技能库持久化 | 经验证的战术条目：前提、效果、取消条件、正反例、版本指纹。 |
| lab-play / open-play | 固定根的局面题 / 完整开局团队评测（[EVAL_PLAN.md](../EVAL_PLAN.md)）。 |
| 空间推理交给环境算 | 路径、可达、先后手、碰撞范围一律由裁判和走法生成器计算，模型不凭直觉估距离。 |

| 不能照搬 | 原因与对策 |
| --- | --- |
| Factorio 全信息、单人、确定性 | 四暗有隐藏身份、两敌一友、席序。每个谓词必须分**棋手侧**（只读 Observation 与公开证据）和**研究侧**（相容盘、真值只做标签）。 |
| “脚本跑通”即成功 | 军棋里脚本执行成功不代表着法好，必须同根配对、换相容盘、换搭档/敌手、团队终局。 |
| 任意代码执行 | 保持窄动词白名单与单次提交；跨回合计划每手重验前提（已有设计裁决）。 |
| 模型逐手下棋 | 模型只作离线研究助手写假设和谓词；不进对局热路径，不接触原始棋谱内容和个人标识。 |

## 4. 地基分层

```mermaid
flowchart TD
  R["L0 裁判（现有 core/observe/sim）"] --> Q["L1 查询动词：可达、先到、封路、威胁、库存范围"]
  Q --> M["L2 战术谓词：前提 / 效果 / 取消 / 正反例"]
  M --> T["L3 着法变换：一手前后谓词差分"]
  T --> H["L4 真人着法解读：对比解释 + 未解释残差"]
  T --> F["L3b 阵型变换：布局决定哪些谓词可成立"]
  H --> L["L5 训练消费：提名 / 特征 / 计划 / 选题"]
  F --> L
  L --> E["团队终局配对评测（EVAL_PLAN）"]
```

**L1 查询动词（复用现有 `sim/` 原语，不造平行 v2）**。项目里其实已有十余个按单次实验写出的 C++ 公开查询原语，分散在不同头文件里，尚未收口成统一只读接口：

| 拟定动词 | 已有可复用入口（只读核查） | 当前缺口 |
| --- | --- | --- |
| 旗险与公开拦截 | [public_threat_evidence.h](../../sim/public_threat_evidence.h)（`visible_flag_threat`、`visible_intercept`、`next_visible_actor`）、[flag_interception.h](../../sim/flag_interception.h)（`public_flag_threats`、`public_hq_attack`） | 仅服务各自探针，未统一挂到窄指令分发与差分输出 |
| 军衔范围与战损库存 | [rank_inventory.h](../../sim/rank_inventory.h)（`compatible_rank_mask`、`constrain_rank_inventory`、`RankStock`）、[capture_ledger.h](../../sim/capture_ledger.h)（`collision_losses`） | 未与动作前后差分拼接成统一结构 |
| 区域先到与门口占用 | [regional_arrival.h](../../sim/regional_arrival.h)（`project_quiet`、`reaches_gate`、`regional_ready`）、[early_route.h](../../sim/early_route.h) | 只覆盖单门口，缺多目标先后手对比 |
| 接力与开线 | [public_relay_screen.h](../../sim/public_relay_screen.h)（`public_relay_contacts`、`public_relay_reply`）、[relay_continuity.h](../../sim/relay_continuity.h) | 未接入通用反事实差分接口 |
| 封营、逼迫与反吃 | [camp_control.h](../../sim/camp_control.h)（`publicly_mobile`、`next_empty_camp`、`camp_choices`）、[exchange_counterplay.h](../../sim/exchange_counterplay.h)（`flag_road_pressure`、`guarantees_interception`） | 各自定义返回结构，缺统一 schema |
| 公开终胜与静步时钟 | [visible_terminal.h](../../sim/visible_terminal.h)（`visible_terminal_board`、`visible_result`）、`Observation.quiet_clock` | 已独立工作，需并入同一查询快照 |
| 窄指令执行入口 | [public_defense_script_audit.cpp](../../tests/public_defense_script_audit.cpp) | 当前只认单个 `assess-defense` 动词 |

因此 L1 的正确做法不是重写，而是**抽壳收口**：用只读聚合结构包装上述现役原语，明确区分棋手侧（只消费 `Observation` 与 `OpeningMarks`）与研究侧（可消费兼容盘与真值），并用“同观察换兼容底牌输出逐位不变”做隔离测试。

**L2 战术谓词**。先从书例和已有票里取 8 个，每个写成可检查合同：护旗挡路、封援、让路/清路、试探、空炸/反炸、排雷后补位、双威胁、梯队接力。格式建议：

```text
motif: support-cut
precondition(obs):  敌援 X 在 k 手内可先于我方接力者到达旗口
effect(obs, move):  落子后 X 的最短到达 > 我方兑现时刻，且对家进路仍开
cancel(obs'):       X 公开改线 / 工兵可绕 / 对家退场
fixtures:           正例、工兵绕行反例、敌援后行动反例（见 book-to-junqi-training）
```

**L3 着法变换与阵型变换（L3b）**。对任一手 m，用 `apply_checked` / `project_quiet`（棋手侧只推公开可确认状态变化，碰撞保留公开结果分支）计算落子前后所有 L1 查询值与 L2 谓词的差分，例如“我方到敌旗最短手数 7→5，可威胁我旗的敌子 2→1，对家进路被占用”。同一根对全部合法着计算，就得到**对比解释**：m 是哪些效果的唯一或最廉价实现者。阵型变换（L3b）复用 [formation_pair.h](../../sim/formation_pair.h)（`cover_flag_entrances`、`open_one_flag_entrance`、`opening_ready_count`、`formation_one_swap`）与已穷尽的 84 张雷型图（[换路与雷型](full-mode-route-choice-and-mine-patterns.md)），测单次换位或雷型切换如何改变开局 N 手内可成立的 L2 谓词集合。

**L4 真人着法解读**。在已严格重放的前缀上（如 168 个布局族、23,390 手的 [真人谱复算](full-mode-archive-pressure.md)）逐手跑 L3，统计：
- 覆盖率：多少手至少命中一个谓词；
- 对比性：命中的效果是否在同根多数合法着里不成立；
- 兑现追踪：从启动到兑现、取消或转防的片段；
- **未解释残差**：不命中任何谓词的手按阶段聚类，作为下一批谓词的来源。

只输出聚合统计和匿名根号；原谱内容与昵称不进模型上下文。“高手这样走”只是假设来源，不是标签（[STRATEGY_HYPOTHESES.md](../STRATEGY_HYPOTHESES.md)）。

**L5 训练消费**，按瓶颈对症：谓词作**提名器**（补覆盖）、谓词差分作**特征**（补别名）、谓词 + 取消条件作 **option**（多手计划）、残差和反例作**选题**。每一项单独配对评测，确认时关闭教师。

## 5. 每层的验收门槛

| 层 | 必须先通过 |
| --- | --- |
| L1 | 合成疏盘夹具；与 `legal_moves` 及被包装原语逐项一致；棋手侧换底牌不变；确定性复跑 |
| L2 | 每谓词至少一正两反夹具；请求校验拒绝越权 |
| L3 | 同根全合法着差分可复算；耗时 p50/p95 实测 |
| L4 | 只用通过严格前缀的谱；开发/确认按布局族分组；残差比例如实报告 |
| L5 | 同父代、同预算、独立布局与陌生搭档的团队分区间；局部改善不替代终局 |

## 6. 建议的串行顺序（需主控决定是否插队）

1. 现役票 `test-publicly-verifiable-flag-defense-nomination` 本身就是第一个 L2 谓词（护旗/移除威胁）。建议在其回执里顺带把结果固化成第一条谓词合同格式，不另开票。
2. `unify-public-query-verbs`：收口复用 `sim/` 现有 4 类公开原语（旗险拦截、区域先到、接力开线、封营库存），挂入窄指令读取接口并通过换底牌隔离测试。
3. `encode-book-motif-fixtures`：把 8 个谓词写成统一合同与正反夹具，仅验机制。
4. `diff-move-and-formation-transforms`：L3 同根全合法着差分 + L3b 单换位阵型差分，先在合成局验收。
5. `explain-strict-human-moves`：L4 在严格重放的真人前缀上统计覆盖率、对比性与未解释残差（开发批先跑）。
6. 之后再按残差和瓶颈选 L5 的一个消费方式开训练票。

每张票仍守 800 行产品代码、500 行文件、60 行函数预算；查询动词与差分留在 C++，Python 只编排与统计。

## 7. 需要用户决定

- **插队与否**：上面第 2–5 票是否排在现役护旗提名票之后，或与其交替。
- **模型写谓词**：是否允许 Codex/LLM 离线起草新谓词代码（只看合成夹具和聚合统计，不看原谱原文），再由测试和配对评测把关。
- **首批谓词优先级**：护旗、封援、梯队接力等的先后。

未确认项：QQ 目标房规则仍 pending；相容盘的概率校准未覆盖；L1–L5 耗时、吞吐、峰值内存均未测。

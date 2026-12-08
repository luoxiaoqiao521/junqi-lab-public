# 开发流程对抗评审

基线为本工作树 `141b91c`。另只读核对主控分支 `143a592` 的链 H 票书。本轮只写本文，未构建、跑对局或读取人谱。

## 逐条核对

| 环节 | 证据与修正 |
| --- | --- |
| 01 计划对齐 | 票书、裁定、验收和权限边界已有。现役指针却分叉：`ops/CONTINUE.md:40–56`、`ops/progress.json:2–5` 仍给 C 系列／P0 口径，`ops/state.json:14–35` 同时列 OPS1 与旧队列，`docs/PLAN_EXPERT_FIRST.md:36–44` 已排 Chain H。派票先核 HEAD、当期票与权限。 |
| 02 执行前评审 | 有过前置框架审核和待办反证审计，也有语法／范围预检和扩量前根差分。缺的是派票前的**规格前提核查**。约十次是历史自述，交接的五条归因不能推广到全部，M0 有一项是主控自查，T2a 数据缺口也由主控订正。见 `docs/REPORTS/FRAMEWORK_REVIEW-20261116.md:7–15`、`docs/REPORTS/backlog-audit.md:8–31`、`docs/ENGINEERING_RULES.md:79–85,90–100`、`docs/HANDOFF_COORDINATOR.md:94–109`、`docs/decisions.md:266–274`、`docs/TICKET_T2A.md:18–25`。 |
| 03 依赖拆解 | BACKLOG 有依赖与成本，合链是新的执行方式。正式链 H 已展开 H1→H2→H3，每段有独立回执和脚本。仍应核 H2 的 T1 对照是否具备七项所需逐手材料，以及 H3 的数据、模型、推理与发布依赖边界。见 `docs/BACKLOG.md:66–75`、`docs/decisions.md:341–349`、`143a592:docs/TICKET_CHAIN_H.md:4,12–32`、`AGENTS.md:37,72`。 |
| 04 步骤复审 | 已有阶段通过才推进、错误停止、成熟棋手扩量门槛。链 H 也有预算停点、冻结门禁与逐段验收。缺的是**段间接口和进入证据**。H1 验可用合法逐手与独立留出覆盖，H2 验两端可同口径计算并保留缺测，H3 先核隔离、改着与延迟再开 79 块。见 `docs/ENGINEERING_RULES.md:81–88,90–101`、`143a592:docs/TICKET_CHAIN_H.md:4–10,17–34`。 |
| 05 开发与自测 | OPS1 已验范围、冻结探针及验证协议。本基线 `tests/verify/` 只有 `ops1.py`，历史票沿用各自夹具和实验脚本。研究结果为负或未定仍可验收为有效回执。见 `docs/DISPATCH_TEMPLATE.md:12–18`、`docs/REPORTS/ops1-protocol.md:5–10,35–44`、`docs/decisions.md:326–330`、`docs/HANDOFF_COORDINATOR.md:74–82`。 |
| 每步 Review | 已证实主控门禁、独立复算及选定的差异复核，未证实常态化独立源码审查。定向复核还应覆盖规则／席序、导入兼容、标签与统计循环、发布入口。编译隔离和换底牌互补，复算统计也无法发现被测对象自判。见 `docs/decisions.md:271–274,296–300`、`docs/ENGINEERING_RULES.md:6–28`、`docs/HANDOFF_COORDINATOR.md:80–91`。 |
| 端到端 | 「任何测试都没有」错误。全量 check 调用原生集成和 Node DOM 替身，覆盖练习日志逐手分、模拟→review→replay→页面、合成档案→import-jgs→replay→页面，还有视角及归因显示。历史也实跑发布启动和严格导入。缺的是经常运行的**打包入口→真实浏览器**确认、研究棋手逐手日志载入，以及可由用户落子的练习入口。当前默认生成自动对局，赛后档案显示事件与走势，缺每手策略解释。见 `tools/check.ps1:125–145`、`tests/web_logic.cjs:73–93,132–155,183–209`、`docs/REPORTS/flag-practice.md:33,50`、`start-mvp.ps1:59–74`。 |
| 新策略前端 | 限制在 `web/app.js:37–38,230–255`。帧白名单拒绝原生写出的 `flag-route-learned`；认证和信念策略沿用证据族帧标签时可载入，但局头显示「未知棋手」。`web/review.js:149–165` 只按归因字段显示。先补一条原生新策略导出→加载断言，再决定发布范围。见 `sim/decision.h:193–206`、`sim/main.cpp:415–427`、`docs/decisions.md:320–324`。 |
| 回流排查 | 已回流为依赖闭包、真值不变量、独立裁决、冻结审计、状态门禁和按功效选样。P0-3b 执行发现→停票→改规格→续做，M0 门禁过但业务未过→保留分支。缺的是派前复用相关事故、明确回到计划还是实现，以及更正后同步现役指针。见 `docs/decisions.md:132–136,211–226,260–294`、`docs/REPORTS/p0-3b-certified-win.md:3,11–32`、`docs/REPORTS/state-gate-fix.md:5–18`。 |

### 项目层面

- 学习、评测、入池已有部件和历史运行。L1 验过更新和保存重载，T2a 跑过整局配对，历史学生据整局风险留作开发。待补的是现役高手链的连续更新、独立晋升及发布回退的串接。T0 的 A/B/C 均在冻结 v3 桌上，B/C 的显著增益相对 A，B/C 对 v3 得分仍为 34–37%。见 `docs/REPORTS/l1-learning.md:3–9`、`docs/REPORTS/deadline-student-promotion.md:22–28`、`docs/decisions.md:296–304,326–330`。
- 真人已有规则证据和 C3 留出先验。缺的是模式可信、来源隔离、同规则可比的高手行为参照；计划里的着前／着后价值差需经过反事实比较才能归因。见 `docs/decisions.md:44–47,143–150`、`docs/REPORTS/c3-human-layout-prior.md:36–59`、`docs/PLAN_EXPERT_FIRST.md:14–23`、`docs/EVAL_PLAN.md:47`。
- 主控长会话已有状态、索引、短派单和阶段换主控方案。红线 1 措辞明确待用户裁定，现有离线路径可继续。算力先做本地探测再提预算，SiguoZero 属参考选型，未找到必经的用户审批节点。见 `docs/REPORTS/coordination-and-context-budget.md:51–67`、`docs/PLAN_EXPERT_FIRST.md:36–38`、`docs/decisions.md:326–339`、`docs/PLAN_LEARNING_LOOP.md:68–80`。

## 执行前预检清单

**静态**可在派发前查；**探针**需最小复算、夹具或只读回放，再决定是否实施或扩量；**实测**由相应实验确认，派前写反证和停点。

| 查什么 | 已发生的事故与可检阶段 |
| --- | --- |
| 基准与字段来源 | **静态｜C1**：表格误抄另一策略的 5.8%；重构以冻结件为准。见 `docs/REPORTS/decision-audit-and-architecture-correction.md:49–55`、`docs/REPORTS/c1-belief-module.md:79`。 |
| 裁决与不变量 | **静态｜C5b**：真值残局 WDL 覆盖公开类 2，会在合法换底牌时翻转。先列输入权限和公开单值条件，运行再做阴阳性对照。见 `docs/decisions.md:211–226`。 |
| 分类轴与残差 | **静态｜C5b**：信念缺口与规划错误可共存，原票误写成互斥。派前写一个同时成立的反例。见 `docs/TICKET_C5B.md:92–108`。 |
| 复用定义与可定义域 | **静态｜C5b**：引用了 C5 从未定义的合并旗路成本，且不亮旗四暗的可见旗指标分母为零。核原实现和回执，分项计量。见 `docs/TICKET_C5B.md:79–90`、`docs/REPORTS/backlog-audit.md:18`。 |
| 分子拆分 | **静态阻止误判，探针给真数｜C5→C5b**：12 次非工兵撞雷全是炸弹同消，普通子为 0。先核军衔和规则。见 `docs/decisions.md:228–239`、`docs/REPORTS/c5b-review-taxonomy.md:44–53`。 |
| 指标适用域和因果 | **静态｜C5b**：用 0.11%／1.33% 的窄指标推出隐藏信息几乎无关，遗漏同批 96.81%／10.06% 的信念缺口。见 `docs/REPORTS/c5b-review-taxonomy.md:28–42`、`docs/REPORTS/coordination-and-context-budget.md:55–57`。 |
| 对比、分母和成本同源 | **静态｜C4a**：768 局借了 C2 的 1,032 秒，实为 2,024.138 秒，另有 F2 与 A01−A00 串引。票据引用原表同行。见 `docs/REPORTS/backlog-audit.md:31`、`docs/REPORTS/coordination-and-context-budget.md:55–57`。 |
| 候选改动与实际改着 | **探针｜C2→C4a**：把否决和代价当成必有棋力差的因子。不亮旗 A01−A00 为 0，代价臂有候选差，样本里可证必败实选仍为 0；逐手及域外等价未证。见 `docs/TICKET_C4A.md:14–21`、`docs/REPORTS/c4a-prior-and-cost.md:32–42,66–76,132`。 |
| 规范化与泄漏单位 | **静态｜C3**：票书把镜像折叠写进先验估计，会擦掉侧偏。镜像合并用于切分，估计保留方向。见 `docs/TICKET_C3.md:44–56`。 |
| 留出块数 | **探针｜C3**：固定开发／确认要求留出 9 块，盘点后发现总共只有 9 个不可拆分量。聚合盘点后才锁定嵌套留出。见 `docs/TICKET_C3.md:101–115`、`docs/REPORTS/c3-human-layout-prior.md:36–42`。 |
| 门禁与边界是否冲突 | **静态｜C3**：原票禁跑打包，与全量 check 冲突；应按白名单拒绝研究数据入包。见 `docs/TICKET_C3.md:95`、`tools/check.ps1:130–135`、`tools/check_engineering.py:27–34`。 |
| 复盘证据是否到达实选 | **静态可发现两路，实测才能推翻机制｜P0-3b**：原票认为改终胜单条件即可；120 局同根回放显示证据臂 180 次漏选都只由复盘口径证旗，轻量条件 181 根触发 0 次。把同根核对写成第 0 步。见 `docs/REPORTS/p0-3b-certified-win.md:11–32`。 |
| 目标桌及主要损失 | **静态／探针｜P0-3c**：53/60 静步和来自四席同策略，v3 桌实际 2–3/96，主要是负局。先核原面板，缺目标桌再做最小配对。见 `docs/decisions.md:247–258`。 |
| 特征能否区分正反例 | **静态可造反例，实测给覆盖｜M0**：聚类键只看局面，无法区分同区域的回返或旗距倒退。派前用一对反例检查键。见 `docs/decisions.md:260–270`。 |
| 独立裁决 | **静态｜M0**：B/C 用的先验也给自己判分。派前查各臂→裁决者依赖。见 `docs/decisions.md:271–274`。 |
| 盲测能否跨臂发现 | **实测｜M1**：Top-10 全来自旧 A，未证成新模式。派前写定停止条件与非 A 覆盖要求。见 `docs/decisions.md:283–286`。 |
| 诊断产物有没有更新消费者 | **静态／周期复盘｜M0/M1 后改线**：多个诊断票没有接到参数更新，既有学习器闲置。派前写清产物如何被下一步实际消费；是否提高整局收益留给实测。见 `docs/decisions.md:285–294`、`docs/PLAN_LEARNING_LOOP.md:9–18`。 |
| 训练与对局的信息用途 | **静态｜C5b→学习环**：旧文把真值禁令扩大到所有训练目标，和已用的信念监督冲突。审查真值字段的输入、标签及推理出口，训练用途按最新裁定。见 `docs/decisions.md:193–202,290–293`。 |
| 可辨效应与停点 | **探针／实测｜T0**：粗算需 282 块，按历史方差和 t 功效修为 309；24 块跨零曾被读成停滞，79 块证成相对 A 的增益。先估功效，效果和截断须实测。见 `docs/TICKET_T0.md:13–15`、`docs/REPORTS/t0-measurement-power.md:15–49`、`docs/decisions.md:296–304`。 |
| 实物粒度与消费者 | **静态｜T2a**：宣称已有逐手教师记录，冻结件只有逐局摘要，实际再生 1,152 局。派前验字段、粒度和重建成本。见 `docs/TICKET_T2A.md:18–25`、`docs/REPORTS/t2a-distill-v3.md:5–22`。 |
| 生命周期 | **探针｜状态门禁**：快照一提交就自判过期。用隔离的生成→提交→校验验证。见 `docs/REPORTS/state-gate-fix.md:7–14`。 |
| 迁移前列调用方 | **静态／探针｜OPS1**：范围迁移后旧串行夹具找不到入口。列出旧路径引用，优先跑真实调用方夹具。见 `docs/REPORTS/ops1-protocol.md:29–33`。 |

## 晋升规则草案

- 候选对该用途的现用发布（或明确要替换的父代），冻结 v3 及其它冻结策略作分桌锚点。单席替换、四席轮换，块内固定布局、首手、其余三席及预算，另看未见搭档与敌手。见 `docs/EVAL_PLAN.md:7–9,20–28,42–45`、`docs/decisions.md:341–345`。
- 分报不亮旗／司令阵亡亮旗两档四暗。提案以目标发布档为主，另一档按预登记回撤界检查；两档收益声明先写清共同判定与多重比较口径。共用布局不能算双倍独立块，全明用于诊断。见 `docs/REPORTS/t0-measurement-power.md:9–15,34–49`、`docs/decisions.md:159–172`。
- 棋力晋升拟登记 **5pp 最小关注效应**。T0 的 309 块／档是单个预定对比真实差为 5pp 时、双侧 5% 检出非零的名义 80% 功效（半宽约 3.50pp）；迭代 79 块对应约 10pp、半宽 7pp。若要求区间下界超过正的最小收益，须另算功效。事先固定显著性、实际收益及回撤界，分报截断端点与块区间、快败、100／140、成本和回退。证据不足留在开发池。见 `docs/EVAL_PLAN.md:9–10,30–45`、`docs/REPORTS/t0-measurement-power.md:32–49`。
- 开发后锁单一候选、制品、主比较、样本量与停点。**每项晋升决定只做一次确认**，启动、结算分别追加，终止也计一次；看过结果再改候选需新确认来源，复用只按预定多重比较方案。台账允许累计登记，一次性确认是本草案的操作规则。见 `docs/EVAL_PLAN.md:37–39`、`ops/PROMOTION_PANEL.md:3–7`、`docs/ENGINEERING_RULES.md:87`。
- 真人单独留出，按来源、布局族与规则分层，供目标分布、校准、着法与搭档配合诊断。隔离教师训练及晋升数据；着法匹配不能替代团队分或外推真人胜率。见 `docs/EVAL_PLAN.md:16–18,25–27,47`、`docs/ENGINEERING_RULES.md:100–101`。

## 不值得照搬的成本

- 不为例行改动组织双全量评审，也不为每段另派代理重复读上下文。静态核查放短票书，复用自动门禁，在规则、隔离、统计或发布接口有风险时定向评审。
- 文档或已有冻结哈希的验收复用既有证据，按变更选择快检或完整 check。研究阶段少用确认集；两臂两档 309 块约 4,944 局／217 分钟，实际随版本而变。见 `docs/TASKS.md:17`、`AGENTS.md:72`、`docs/REPORTS/t0-measurement-power.md:36–49`。
- 不设逐票用户对齐或第二套回执索引。用户参与授权与目标分歧，工人沿用格式 R；规则或消费者入口改变时补对应冒烟。见 `docs/DISPATCH_TEMPLATE.md:3–25`、`docs/PLAN_EXPERT_FIRST.md:36–38`。

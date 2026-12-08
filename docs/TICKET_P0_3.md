# 票 P0-3 `p0-3-conversion-diagnostics`：测量优势到终局的兑现（0 新对局，重放既有 120 局轨迹）

| 项 | 值 |
| --- | --- |
| 分支 | `codex/p0-3-conversion-diagnostics`，从 `main`（`6bf61a0`）开出 |
| 依据 | [BACKLOG §1 P0-3](BACKLOG.md#p0-3-测量优势到终局的兑现) · [待办审计](REPORTS/backlog-audit.md) · [交接说明](HANDOFF_COORDINATOR.md) · [EVAL_PLAN](EVAL_PLAN.md) |
| 性质 | **只读轨迹重放与兑现诊断器**。0 新对局、不改棋手、不改规则、不训练、不接选着 |
| 允许修改 | `ops/task.json`、`docs/`、`tests/`、`sim/`（仅限必要的裁判侧复盘诊断头，不得改生产模拟／回放输出字节；若 `tests/` 足够则保持 `sim/` 零改动）、`tools/build.ps1`、`tools/integration.py`、`tools/check.ps1`、`.coreflow/` |
| 禁止修改 | `core/`、`observe/`、`belief/`、`strategy/`、`config/`、`web/`、`data/raw/`、`third_party/`、`QIPAN/`、`新建文件夹/`、`Layout library/` |

## 1. 要验证的可证伪问题

C4a 在四暗不亮旗平均 177.29–179.69 手（140 手后未结 72–78／96）、亮旗平均 171.39–184.47 手（140 手后未结 70–79／96）；C5b 的 120 局实盘复盘中 `≤6` 子残局根为 `0`；C5 的两道必胜转必负是合成短钟夹具。现有证据尚未回答：

1. **在完整四暗对局中，不偷看底牌、不用事后终局回写的前提下，公开可证的兑现窗口究竟出现多少次？**（若严格窗口命中极少或为 0，说明瓶颈在进入窗口前或公开可证判据覆盖不足，不得硬凑命中。）
2. **一旦某队首次进入公开优势窗口，最终是顺利兑现（胜）、走成 70 手静步自然和、被对手中途反吃逆转（负），还是触发截断未决？从首次窗口到终局还需多少手？中途是否发生攻子损耗或己方席位退场？**
3. **实局残局的子数下探到什么区间停止？** 为什么 C5b 实局 `≤6` 子根恒为 `0`？

## 2. 硬边界：反事后回写与真值隔离

1. **严禁事后回写（「禁止用之后的终局回写『当时已有优势』」）**：
   第 `t` 手走前（`seq == t`，行动席 `actor = state.to_move`，行动队 `T = team(actor)`）是否命中窗口 `W`，只能读取截至第 `t` 手走前的因果公开与当席可见状态：
   - `Observation view = observe(before, actor)`（四暗 `OwnAndPublic`）；
   - `OpeningMarks known = public_support(before, history)`（即 `PublicReplyHistory` 推进到第 `t` 手走前的 `M_known` 硬相容掩码，复用 `sim/review_taxonomy.h:10-37`）；
   - 公开退场数组 `before.out`、公开静步计数 `view.quiet_clock`、手数 `view.ply` 与 `Rules`。
   **严禁读取第 `t` 手之后的任何事件／终局，严禁读取隐藏 `before.rank_at` 或对家／敌席未公开底牌。**
2. **每局统计单位固定为「全局时间序首个触发窗口」**：
   对每个预登记窗口定义 `W_k`，沿 `t = 0, 1, ..., T_end - 1` 扫描：
   - 若全局无任何走前根满足 `W_k`，记该局 `hit = false`，保留在总局数分母 `N = 60` 中；
   - 取全局**首次**满足 `W_k` 的手号 `t*`，在 `t*` 当场锁定占优队 `T* = team(actor(t*))`（同一局后续再次满足 `W_k` 的根另计入 `total_root_hits`，不重复计入每局兑现分母 `n_hit`）；
   - 相对 `T*` 统计该局最终裁判结局：自然胜（`1`）、自然和（`0.5`）、被反胜／逆转负（`0`）、截断未决（保留在 `n_hit` 分母，按 [EVAL_PLAN §3](EVAL_PLAN.md#3-得分截断与不确定性) 报未知结局界 `[A / n_hit, (A + U) / n_hit]`，不得剔除或折算为 `0.5`）。
3. **机械隔离门禁（16/16）**：
   同 C5b A5 口径，固定共同公开前缀并一致置换隐藏真值（16 组配对 + 16 组故意读真值的阳性对照）：所有公开窗口谓词（`W1`、`W2`、`W3`）的触发布尔值与选定窗口类型在合法换底牌下必须 **16/16 逐条不变**，阳性对照可翻转。

## 3. 预先冻结的三档公开窗口定义（并列报告，不挑口径）

以下三档从严格公开可证终胜到公开结构优势预先冻结，全部用 C++ 原生规则与 `belief/` 掩码计算，Python 只做聚合与块重采样：

### 3.1 `W1`：一手公开可证终胜（`cert_1ply_win`）

走前仅剩唯一存活敌席 `e`（`occupied_enemies(view) == (1u << e)`），且当席存在至少一条合法着 `m`（目标属 `e`），在 `M_known` 的所有相容军衔下均立即赢得整局：

1. **公开定真旗拔除**：`available[m.to] == (1u << Flag)`（例如 `e` 的另一大本营假旗子此前已走出或被吃未灭席，Hall 库存将 `m.to` 唯一收窄为 `Flag`），`rules.flag_eliminates == true`，`resolve(actor_rank, Flag, rules)` 移除军旗，且不触发和棋优先（`!(rules.draw_before_win && next_quiet_clock >= rules.no_progress_limit)`）。注意 `core/state.cpp:163-175`：拔除最后敌旗在 `retire_exhausted` 之前结算，即使攻方是本队最后可动子且入营锁死或同归于尽，裁判仍判本队胜。
2. **公开可证耗尽敌最后可动子**：`rules.eliminate_exhausted_movers == true`，`m.to` 属 `e`，`collision_outcome_mask(actor_rank, available[m.to], rules)` 不含 `DefenderWins`（目标必被移除），`e` 的其余全部在盘格 `n != m.to` 均公开不可动（`Board::get().node(n).kind == NodeKind::HQ` 或 `(available[n] & ~((1u << Flag) | (1u << Mine))) == 0`），**且本队在移除后仍至少保有一枚可动子**（对家仍在场，或本席除 `m.from` 外另有 `can_leave_node` 真子，或 `m` 必为 `AttackerWins` 且 `m.to` 非 `HQ`——防止触发 `core/state.cpp:172` 的 `SimultaneousExhaustion` 截断！），同时不触发 `draw_before_win`。
3. 另单独记录：若 `public_singletons && small_root(view)`，C5 残局判定器公开解为 `Win` 的根数（预期实局为 `0`，作一致性核对）；以及 `W1` 命中时现役策略**实际选中终胜着 vs 漏选**的次数。

### 3.2 `W2`：公开可证短窗夺旗／拔席机会（`cert_short_window`）

分列 `W2a`、`W2b` 与合并 `W2 = W2a || W2b`（不含已满足 `W1` 的同手直接整局终胜，或并列报含／不含 `W1` 并在表头写明）：

- **`W2a`（双敌在场时一手公开可证拔掉一席且无敌方立即一手公开夺旗反杀）**：敌方两席均在场，当席存在合法着 `m` 对某一敌席 `e` 满足 3.1 的公开定真旗拔除或公开耗尽 `e` 最后可动子，且按 §3.2.1 裁定口径着后不存在立即敌方一手夺旗风险。
- **`W2b`（`M_known` 已定真旗的 `≤2` 跳公开无雷通路）**：复用 `sim/review_taxonomy.h:97` 的 `flag_plan(proven, available, rules)`，存在在场敌席大本营 `hq` 满足 `available[hq] == (1u << Flag)`、`hops[hq] <= 2`，且 `hq` 邻接道路无任何该敌席 `Mine` 相容格。
- **对照诊断（单列，不并入 `W2` 认证口径）**：把 `available[hq] == (1u << Flag)` 放宽为 `(available[hq] & (1u << Flag)) != 0`（相容旗但未定单值）时的 `≤2` 跳无雷计数，显式标注为「相容候选对照，非公开可证优势」，防止混淆「可能夺旗」与「已证优势」。

#### 3.2.1 2026-12-06 裁定：`W2a` 后状态公开投影与首实际行动席口径（采纳问题卡指正）

接单方问题卡准确指出：直接调用 `sim/public_flag_reply.h:104` 会因入大本营守卫（`:108`）与被攻席耗尽守卫（`:88-90`）将两类 `W2a` 候选提前判为 `Unresolved`。现裁定如下：

1. **在诊断／测试侧仅基于 `Observation`、`M_known` 与 `Rules` 投影已证拔席后状态**，不修改现役 `sim/public_flag_reply.h` 原函数语义：
   - 对 `m` 在 `M_known[m.to]` 下的每个相容碰撞结果分支（仅可能为 `AttackerWins` 或 `BothRemoved`），先更新 `m.from`/`m.to` 与 `marks`，再将已证退场的敌席 `e` 在投影 `view` 与 `marks` 中整席清空（对齐 `core/state.cpp:28-36`）；
   - **注意双敌在场时的 `retire_exhausted` 边界（`core/state.cpp:164-166`）**：因另一敌席 `e2` 仍在场，`!team_lost` 成立，裁判仍会对行动席 `actor` 执行 `retire_exhausted`！故投影中须检查 `actor`（本席身份已知）是否仍保有 `can_leave_node` 可动子：若无，且对家已退场则本队直接判负（判 `Risk`，非 `W2a`）；若无但对家在场，则 `actor` 亦随 `MovablePiecesExhausted` 整席清空后再进入轮转检查；
   - 若着后触发 `truncation_cap` 或静步判和上限（注意 `reset_on_capture_only`），判 `Unresolved`。
2. **「着后紧邻敌席」明确定义为着后第一个实际能行动的席位**：
   - 从 `next_seat(actor, rules)` 起按轮转顺序复用 `reply_mobility(view, marks, seat, known, rules)`：
   - 若对家在场且 `reply.certain == true`（对家在所有相容世界必有合法着先行动），则着后第一实际行动席是对家而非敌席，该分支判为 `Clear`（无需展开对家应手）；
   - 若对家已退场或可能暂堵跳过（`!reply.certain`），继续检查剩余敌席 `e2`：若 `reply.flag_capture == true` 判 `Risk`；若 `reply.certain && !reply.flag_capture` 判 `Clear`；其余席序／机动未定情形判 `Unresolved`。
3. **仅当 `m` 的全部相容碰撞分支均为 `Clear` 时认证为 `W2a`**；含 `Risk` 或 `Unresolved` 一律不认证。夹具中补一例验证该后状态投影（含对家确定先走 `Clear` 与剩余敌席一手夺旗 `Risk` 对照）。

### 3.3 `W3`：公开二打一席位优势窗（`public_2v1_seat_lead`）

走前公开退场状态 `out` 显示行动队两席均在场（`friendly_active == 2`）且敌队仅剩一席在场（`enemy_active == 1`）。

- 按 [BACKLOG §1 P0-3](BACKLOG.md#p0-3-测量优势到终局的兑现) 要求，**净子差不写入 `W3` 触发条件，仅作分层报告**：在 `t*` 按全盘公开占位差 `net_pieces = friendly_occupied - enemy_occupied` 分三层（`< 0`、`0..4`、`>= 5`）统计兑现胜／和／反胜负／截断及剩余手数。

## 4. 输入数据、零新局约束与指标表

1. **主面板（120 局四暗完整轨迹，0 新对局）**：
   - 读取 `build/c5b/trajectories/{flag-route,flag-route-evidence}/900000.jsonl`..`900059.jsonl`（若工作目录缺失则按 `tests/c5b_review_ledger.py:22-37` 由同一引擎、规则 `config/ruleset-selfplay.json`、观察 `config/observation.json`、种子 `900000–900059` 确定性复原）。
   - **硬门槛**：先验 `flag-route` 总手数 **17,877**、`flag-route-evidence` 总手数 **17,644**，并用原生 `replay` 校验轨迹完整无篡改。不符立即停止上报。
   - 此处无需读取人谱软先验文件（`W1`–`W3` 仅依赖硬层 `M_known`），确保零外部研究数据依赖。
2. **输出统计（两策略各 60 局并列，60 个种子块配对重采样 6,000 次报差值区间）**：
   - **表 1（全盘 100／140 手与终局概况）**：按 [EVAL_PLAN](EVAL_PLAN.md#现役训练与发布) 报 60 局的自然终局与截断、总手数均值／p50／p90／max、第 100 手时已结（分胜负／和）与未结局数、第 140 手时已结与未结局数、首次任一席退场发生局数及手数中位数。
     *(补充只读核对：若本机存在 `build/c4a-prior-and-cost/pairs/summary.json` 或单局摘要 JSON，可在不跑任何新局的前提下附一小表列出 C4a 既有摘要中的 100／140 手已结与 400 手截断分母作跨面板背景对照，须明确标注「C4a 仅有逐局摘要无逐手日志，不混入 120 局轨迹分母」。若文件不存在则写明跳过。)*
   - **表 2（`W1`、`W2`［含 `W2a`/`W2b`］、`W3`［含净子差分层］与相容旗对照）**：每项先报**命中局数分母 `n_hit / 60`** 与总命中根数，再报相对 `T*` 的兑现胜、自然和、被反胜负、截断数、`[A/n_hit, (A+U)/n_hit]` 得分率界、从 `t*` 到终局手数（`min / p25 / p50 / mean / p75 / p90 / max`）、命中局在总手数 `≤100`／`≤140` 内兑现真胜数。
   - **表 3（窗口后中途受挫／反吃机制）**：对命中局统计 `t*` 之后至终局前：（a）`T*` 主动接触发生 `DefenderWins` 或 `BothRemoved` 的次数与局数；（b）`T*` 损失一席由 `2v1` 退化为 `1v1` 的局数及退化后胜／和／负；（c）最终以 `NoProgressDraw`（70 手静步钟满）结束的局数。
   - **表 4（实局残局子数支撑分布）**：全盘在场总子数 `total_alive`（含旗雷，公开可数）每局最小值的分布（`min / p10 / p25 / p50 / mean / max`），首次席位退场时、`W3` 进入时、自然决胜时、静步判和时的在场总子数中位数，以及全 35,521 个决策根落入 `≤6`、`≤10`、`≤15`、`≤20` 子的根数。
3. **落盘汇总产物**：
   `docs/review_inputs/p0-3-conversion-diagnostics.json`（只含聚合统计、种子块配对区间及公开可观测局面哈希／手号示例，**严禁写入任何隐藏真值军衔或个人标识**）。

## 5. 必做合成夹具（确定性原生测试）

按 [待办审计成本表](REPORTS/backlog-audit.md#逐项成本与最小可证伪试验) P0-3 要求，新增确定性原生夹具并接入 `tools/build.ps1`（随全量 `tools/check.ps1` 自动执行）：

1. **优势后被反胜（`counter_loss_after_window`）**：构造合法四暗轨迹，先触发公开优势窗（如 `W3` 公开 2打1 或 `W2` 未兑现），随后劣势方合法夺旗反胜，断言首次窗口锁定原占优队 `T*` 且结局归为 `counter_loss`（不被事后胜者覆盖）。
2. **优势后自然和（`draw_after_window`）**：触发公开优势窗后走满 `no_progress_limit` 静步判和，断言结局归为 `natural_draw`（`0.5`）。
3. **优势后截断（`truncated_after_window`）**：触发公开优势窗后到达 `truncation_cap`（或 `SimultaneousExhaustion`），断言保留在 `n_hit` 分母中且计入未知结局界 `[A/n, (A+U)/n]`，不丢样本、不计 `0.5`。
4. **末子同消与定真旗边界（`last_mover_vs_pinned_flag`）+ 无窗口终胜负对照**：
   - 对家已退场、本席仅剩唯一可动子时，吃掉敌最后可动子但自身同消或入非真旗大本营触发 `SimultaneousExhaustion` 时**不得**误判为 `W1`；而 `M_known` 已定单值 `Flag` 时拔旗**必须**判为 `W1`；
   - 未曾触发窗口即突袭获胜的对局，`hit` 必须保持 `false`（反事后回写负对照）。
5. **16/16 隐藏真值置换不变性 + 读真值阳性对照**。

## 6. 验收条件（做法是验收条件，统计数值本身不是门槛）

| # | 项 | 判定 |
| --- | --- | --- |
| A1 | 四策略审计与 `docs/review_inputs/c1-audit-baseline.jsonl` 逐字节一致；无先验 `flag-route-evidence` 与 `docs/review_inputs/c2-audit-evidence.jsonl` 逐字节一致 | 自动门禁 + SHA-256 |
| A2 | 黄金日志 seed 42 仍为 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d` | SHA-256 |
| A3 | 120 局轨迹手数严格为 `flag-route` `17,877`、`flag-route-evidence` `17,644`，原生 `replay` 全部通过，新增对局数为 `0` | 实测输出 |
| A4 | §5 五组确定性夹具（反胜、自然和、截断、末子同消／定真旗／无窗负例、16/16 换底牌隔离与阳性对照）全部 PASS | `build.ps1` 自动运行 |
| A5 | §4 四张统计表完整交付，分母先行，截断保留 `[A/n, (A+U)/n]`，不含事后回写 | 回执表格 + JSON 留档 |
| A6 | `core/`、`observe/`、`belief/`、`strategy/`、`config/`、`web/` 零改动；Python 未重写规则或相容性判断 | `git diff` + 审查 |
| A7 | 工程预算：产品代码净增 `<= 800` 行（若全放 `tests/` 则产品净增接近 `0`），单文件 `<= 500` 行，新增／修改函数 `<= 60` 行；发布包白名单与字节预算通过 | `check_engineering.py` + 人工核函数行数 |
| A8 | 全量 `pwsh -NoProfile -File tools/check.ps1` 退出 0，回执贴完整输出，同步更新 `docs/REPORT_INDEX.md` | 完整输出 |

## 7. 回执、预算与停止

- 回执路径：`docs/REPORTS/p0-3-conversion-diagnostics.md`（按 AGENTS.md §6：做了什么、逐条验收、产物路径、未确认项与已知差异、实测耗时／吞吐／峰值内存、**本次删除了什么**、需要的批准、全量 `check` 完整输出）。
- 不要在分支上合并 `main`、不要修改 `docs/BACKLOG.md` 或 `ops/state.json`（验收后由主控合并与刷新快照）。
- 软预算 45 分钟（120 局重放约 3 分钟 + 全量 `check.ps1` 约 3.7 分钟），40 分钟保存；若发现票面规格与代码事实冲突，请直接标出原文、证据与影响（交接说明 §8），影响硬约束或验收口径时留一张问题卡停止等待裁定。

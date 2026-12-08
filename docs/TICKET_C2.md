# 票 C2 `player-reads-evidence`：棋手接入信念硬层

| 项 | 值 |
| --- | --- |
| 分支 | 继续用 `codex/c1-extract-belief-module`（**不新开分支，不合并到 main**） |
| 基线 | `9f9ddbe`（C1 验收提交） |
| 依据 | [决策审计](REPORTS/decision-audit-and-architecture-correction.md) · [C1 回执](REPORTS/c1-belief-module.md) · [票 C1](TICKET_C1.md) |
| 性质 | **单因子改动**：只改「攻击未知敌子」这一个评分项的取值方式。其它项、常数、规则、布局、搜索预算全不动 |
| 允许修改 | `strategy/`、`sim/`、`tests/`、`belief/`（只允许补只读查询，不改既有语义）、`tools/{build.ps1,check_engineering.py}`、`docs/` |
| 禁止修改 | `core/`、`observe/`、`config/`、`web/`、`public_sdk/`、`data/`、`third_party/`、`ops/CONTINUE.md` |

## 1. 这张票要证明什么

用户把**合并条件**定为「C2 证明 belief 层真的能用」。因此本票的首要产物不是棋力，而是两条机制事实：

1. **`strategy/` 能在编译期合法到达 `belief/`**，且 `tools/check_engineering.py` 的
   「player dependency reaches truth」断言仍然通过。这就是「层可用」的定义。
2. **公开可证必败的攻击被按构造消除**，不是被调低权重。

实测待消除的缺陷（60 局，见依据回执 §2）：现役棋手选中公开可证必败接触的比率是其可选占比的
**2.21–2.67 倍**（随机棋手 0.89）。原因是唯一生效的接触项是常数 `exposure = 22 − 3 × 军衔`，不读证据。

棋力增益**不是本票的验收条件**（见 §6 A8）。本票只要求把增益**正确测出并如实报告**，
区间跨零就写跨零。把增益写成验收会逼出挑样本，项目明令禁止。

## 2. 不新建棋手族，而是新增一个策略名

**现役策略一律保持逐字节不变**，以保住黄金日志、C1 审计基准与全部历史对照。做法：

- `strategy/flag_objective.h` 的 `FlagObjective::score` 增加一个**可选**参数
  `const OpeningMarks* evidence=nullptr`。`nullptr` 时行为与今天**完全一致**（冻结路径）。
- 新增策略名 `flag-route-evidence`，在 `sim/decision.h` 的 `simulation_policy()` 中识别，
  对应新的 `DecisionKind::FlagRouteEvidence`。
- `random`、`heuristic-1/2/3`、`flag-route` 的代码路径与输出**不得有任何变化**。

## 3. 证据必须是增量维护的，不能每手重建

C1 回执与依据回执 §4.5 已记下现有毛病：`tests/deadline_reply_budget.h` 每次决策都
`OpeningMarks(view,false)`，第二个参数 `false` 把布阵约束也丢掉，等于每手把信念清零。

本票的维护方式：

- 由**调用方**（`sim/main.cpp::simulate` 的对局循环）从第 0 手起持有一个
  `PublicReplyHistory`（`complete_opening=true`），每手用 `advance(before,after,event,rules)` 推进。
- 评分函数只接 `const OpeningMarks&`，自己不持状态、不重建、不推进。评分函数保持纯函数。
- 传给四席的是**共享公开证据** `history.marks()`。它只含公开可知的事实
  （布阵约束、移动过的子非旗非雷、碰撞结果、战损库存），不含任何一席的私有身份，
  因此四席共用是信息隔离安全的，而且**严格弱于**真实棋手能算到的东西。
- **不得**调用 `for_actor` 把某席私有身份并进去后再喂给别席。
- **不得**在 `strategy/` 里出现 `State`、`StepInfo`、`observe()` 或任何 `sim/` 头。

## 4. 接触项的新算法（唯一的算法改动）

对候选着 `m`，当 `m.to` 上是敌子且本席视野里军衔为 `Unknown`：

```
mask     = compatible_rank_mask(view, evidence, m.to)        // 硬层，belief/inventory.h
outcomes = collision_outcome_mask(att, mask, rules)          // belief/evidence.h
```

### 4.1 可证必败直接出局

若 `outcomes == {DefenderWins}`，该着**从候选列表中剔除**（不是扣分）。

唯一例外：若剔除后候选列表为空，则保留全部原候选并**计数上报**（字段 `forced_certain_loss`）。
这种局面是否存在、出现多少次，是本票要测出来的事实，不许假设为零。

### 4.2 不确定时取按存量加权的期望，不引入新常数

```
w(r) ∝ 该敌席「仍可能是军衔 r」的棋子份数        // 由 belief/inventory.h 的 rank_stock 推出
EV   = Σ_{r ∈ mask} w(r) · V(resolve(att, r, rules))
```

`V` **复用 `flag_objective.h` 现有的已知碰撞取值**，不得新编数字：

| 结果 | V |
| --- | --- |
| `AttackerWins` | `+24` |
| `BothRemoved` | `+4` |
| `DefenderWins` | `−80` |
| `Move` | `0` |

`EV` 按既有整数量纲四舍五入后，**取代** `unknown_contact_preference(att)`（即 `22 − 3 × 军衔`）
写入 `MoveScore`。该常数在冻结路径里原样保留，不删。

终胜判定（`public_terminal_flag`）、位置项、资源耗尽项、旗路跳数项**一律不动**。

### 4.3 必须写清的假设

`w(r)` 按存量份数加权，隐含「同军衔棋子可交换、且未知格上的军衔分布与剩余存量成比例」。
**这是实验性占位假设，不是对真人布局的论断**：真人布局明显不是这样放的。
它的作用是给出一个「读了证据、且不含手调常数」的基线，供 C3 测出的人谱先验在 C4 超越。
回执必须原话写明这一点，不得暗示它是已验证的先验。

## 5. 必须补的测试

1. **换底牌隔离（16/16）**：固定公开历史、配置、种子、预算，只换隐藏真值，
   `flag-route-evidence` 的实选着必须逐位不变。按 C1 的做法覆盖不亮旗/亮旗 × 左敌/右敌/搭档置换，
   并保留本席私牌阳性对照（证明测试本身能发现泄漏）。
2. **硬层不被违反**：合成夹具断言 `mask` 永不排除实际军衔
   （沿用 `expect_value` 风格，与 `tests/book_piece_priors.cpp` 一致）。
3. **剔除逻辑正反例**：至少一个正例（有可证必败接触且被剔除）、
   一个反例（结果不唯一，不得剔除）、一个边界（全部候选皆可证必败，走 §4.1 的例外并计数）。
4. **冻结路径不变**：`evidence==nullptr` 时 `FlagObjective::score` 对同一批局面逐项输出与 C1 相同。

## 6. 验收标准

| # | 验收项 | 判定方式 |
| --- | --- | --- |
| A1 | `strategy/` 传递包含 `belief/`，且 `check_engineering.py` 的 truth 断言仍通过 | 贴 `grep -n belief strategy/*.h` 与 check 输出。**这是合并条件的核心** |
| A2 | `strategy/**` 闭包内仍无 `core/state.h`、`observe/filter.h`、`sim/**` | `check_engineering.py` 通过，不得放宽断言 |
| A3 | 现役四策略审计逐字节不变 | 四条命令输出与 `docs/review_inputs/c1-audit-baseline.jsonl` **逐字节**一致 |
| A4 | 黄金日志不变 | `junqi.exe simulate 42` 的 SHA-256 仍为 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`，与 `tests/golden_seed42.sha256` 相同 |
| A5 | **新策略的可证必败归零** | `decision_tie_audit.exe ... flag-route-evidence 60` 的 `certain_loss_moves_per_decision` 与 `share_chosen_contacts_certain_loss` 必须为 **0**，`forced_certain_loss` 另行计数上报。非零即未通过 |
| A6 | 新策略审计留档 | 完整 JSON 存 `docs/review_inputs/c2-audit-evidence.jsonl`，回执贴 SHA-256 |
| A7 | 无差别程度如实报告 | 报 `flag-route-evidence` 的 `share_decisions_with_tie`、`mean_top_tie`、`mean_score_levels`，与 `flag-route` 的 54.2% / 2.95 / 9.5 并列对比。**只报不设门槛** |
| A8 | 配对团队分已按 EVAL_PLAN 测出并如实报告 | 单席替换、座位轮换表覆盖四个位置、按布局族分块、配对差与块 bootstrap 区间、截断按 `[A/n,(A+U)/n]` 上下界。对手/搭档锚定为冻结 `grandmaste_v3`（SHA-256 前缀 `3a6bf250`）。**区间跨零就写跨零，不得宣称收益** |
| A9 | 换底牌隔离 16/16 + 阳性对照 | 贴通过计数与对照结果 |
| A10 | §5 的四组测试全部通过 | 贴输出 |
| A11 | 时延如实报告 | 新旧策略每决策 p50/p95，同机同线程 |
| A12 | 全量 `check` 退出 0 | `tools/check.ps1` 完整输出 |
| A13 | 预算 | 产品代码净增 ≤ 800 行、单文件 ≤ 500 行、单函数 ≤ 60 行；贴 `git diff --stat` |
| A14 | 回执含「本次删除了什么」与 §4.3 的假设原话 | 人工核对 |

A3、A4、A5、A9 是硬门槛。A8 的**结果**不是门槛，A8 的**做法**是门槛。

## 7. 明确禁止

1. 不改现役策略行为；不动 `core/`、`observe/`、`config/`。
2. 不引入新的手调常数（`V` 必须复用 §4.2 表格里的既有值）。
3. 不顺手做增量化、缓存、搜索、门控、价值网络——那是 C4/C5。
4. 不把人谱、昵称、账号或个人标识写进代码、日志、回执或模型上下文；本票**完全不碰**
   `QIPAN/`、`新建文件夹/`、`data/raw/`、`third_party/`。人谱先验是 C3。
5. 不合并到 main，不 push，不改 `ops/CONTINUE.md`。
6. 不联网、不装依赖、不改全局配置。
7. 不宣称棋力提升、阶段完成或 QQ 兼容。

## 8. 回执

`docs/REPORTS/c2-evidence-contact.md`，按 AGENTS.md §6：做了什么；A1–A14 逐条；产物路径；
§4.3 的假设声明；未确认项与已知差异；实测耗时/吞吐/峰值内存（未测写未测）；本次删除了什么；
需要的批准及理由。贴 `check` 完整输出。

提交到 `codex/c1-extract-belief-module`，提交信息末尾加
`Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>`。
顺带把 C1 漏提交的 `docs/TICKET_C1.md` 与 `docs/PIECE_ECONOMY_BACKLOG.md` 一并入库
（已在 `ops/task.json` 的 allowed 内）。

## 9. 预算与停止

软上限 120 分钟，105 分钟保存进度与回执。A8 的配对评测若预算不够，
**先保证 A1–A5、A9、A10 完成**，A8 按已跑完的块数如实报告并写明计划块数与实际块数，不补算、不外推。
受阻只留一张问题卡。

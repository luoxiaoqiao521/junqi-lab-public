# 票 C1 `extract-belief-module`：建立 `belief/` 层

| 项 | 值 |
| --- | --- |
| 分支 | `codex/c1-extract-belief-module`（从 `codex/junqi-wave11a` 当前 HEAD 开出） |
| 基线 | `5d1af96` + 本票前的工作树（含 `tests/decision_tie_audit.cpp`、`.gitignore`、`tools/build.ps1`、四份文档） |
| 依据 | [决策审计与架构修正](REPORTS/decision-audit-and-architecture-correction.md) · [架构决定](decisions.md#2026-12-06-架构修正belief-层与评分口径) |
| 性质 | **纯搬家 + 收口 + 原位置删除**。不新增算法，不改棋手行为，不训练，不发布 |
| 允许修改的目录 | `belief/`（新建）、`core/`（仅新增 `expect.h`）、`sim/`、`tests/`、`tools/check_engineering.py`、`tools/build.ps1`、`docs/` |
| 禁止修改 | `config/`、`observe/`、`strategy/`、`web/`、`public_sdk/`、`data/`、`third_party/`、`ops/CONTINUE.md` |

## 1. 为什么做这张票

实测结论（60 局四暗，见依据回执）：

- 四暗下**已知敌方军衔的接触为 0 次**，`heuristic.h` 的已知碰撞分支与 heuristic-2/3 的碰撞修正从不触发；
  唯一生效的接触项是常数 `22 − 3 × 军衔`。
- `flag-route` 在 **54.2%** 的决策点对最优着无差别，由平局 RNG 决定。
- 现役棋手选中**公开可证必败**接触的比率是其可选占比的 **2.21–2.67 倍**（随机棋手为 0.89）。

推断原语其实已经写好且质量不错（相容掩码、Hall 匹配库存、碰撞证据、公开历史追踪），
但**全部位于裁判侧 `sim/`**，而 `tools/check_engineering.py:22` 禁止 `strategy/**` 传递到达
`core/state.h`、`observe/filter.h` 或任何 `sim/` 文件。`grep -rn OpeningMarks strategy/` 命中 0 行。
**棋手在编译期被挡在证据之外**——这是“不思考”的机制原因，不是权重问题。

C1 只做一件事：把这些原语搬到 strategy 能合法到达的地方。棋手接入是 C2，本票不做。

## 2. 关键裁定：原层序写错了

`docs/ENGINEERING_RULES.md §1` 现写：

```
core → referee → observe → belief → strategy → app
```

把 `belief` 放在 `referee` 之上，于是推断的“自然归宿”变成裁判侧，继而被隔离规则挡住。
**层序本身是这个 bug 的来源。** 本票改为：

```
core → observe → belief → { referee(sim) , strategy } → app
```

`belief` 只依赖 `core` + `observe/observation.h`。裁判侧（`sim/`）与棋手侧（`strategy/`）**都在它上面**，
共用同一份实现（“规则一套，证据也一套”）。
真正要守的隔离不变量不是层的上下，而是第 3 节那一条。

本票必须同步改 `docs/ENGINEERING_RULES.md §1` 的图与说明，并在 `docs/decisions.md` 追加一条接口变更记录
（背景/决定/影响各一两句，按 ENGINEERING_RULES §4）。

## 3. 唯一硬不变量

> `belief/**` 与 `strategy/**` 的任何文件，传递闭包内不得出现
> `core/state.h`、`observe/filter.h`、或 `sim/` 下任何文件。

推论，必须逐条满足：

1. `belief/` 的 `#include` 白名单：`core/types.h`、`core/board.h`、`core/moves.h`、`core/rules.h`、
   `core/layout.h`、`core/rng.h`、`core/expect.h`、`observe/observation.h`，以及标准库。**没有别的。**
2. `belief/` 的任何声明、定义、参数、返回值、成员里**不得出现** `State`、`StateView`、`StepInfo`、
   `ExitReason`、`Result`、`IdentityVisibility`、`Json`、`DecisionScorer`、`SeatDecision`、`SimulationPolicy`。
3. 需要裁判事件的地方，由 `sim/` 侧把**公开可观察字段**拆出来传入（第 6 节给了三处精确签名）。

这条不变量比“层序”重要：它是信息隔离的编译期保证。C2 能不能做，完全取决于本票是否守住它。

## 4. 新文件与迁移清单（逐符号，带源行号）

行号基于本票基线。要求**逐字搬移**函数体，不得借机改逻辑、改命名、改常数、改默认参数。

### 4.1 `core/expect.h`（新建，约 8 行）

| 符号 | 来源 |
| --- | --- |
| `expect_value(bool, const char*)` | `sim/replay.h:11`（原处删除） |

`sim/replay.h` 改为 `#include "../core/expect.h"`。全仓 603 处调用点**不改**（同名同命名空间）。

### 4.2 `belief/evidence.h`（约 115 行）

| 符号 | 来源行 |
| --- | --- |
| `all_evidence_ranks` | `sim/replay.h:71` |
| `public_route_ranks` | `72–85` |
| `public_defender_ranks` | `86–93` |
| `RemovedRanks` | `94–109` |
| `OpeningMarks` | `111–139` |
| `advance_public_ranks` | `140–145` |
| `collision_outcome_mask` | `154–159` |

### 4.3 `belief/contacts.h`（约 72 行）

| 符号 | 来源行 |
| --- | --- |
| `OpeningContacts`、`opening_contacts` | `sim/replay.h:160–178` |
| `SurvivorEvidence` | `179–209` |
| `survivor_changes_attack` | `211–227` |

### 4.4 `belief/inventory.h`（约 142 行）

`sim/rank_inventory.h` **整文件搬移**（`RankAssignment`、`compatible_rank_mask`、`SeatRankInventory`、
`constrain_rank_inventory`、`RankCountRange`、`RankStock`、`rank_stock`）。
原文件删除；`#include "replay.h"` 换成 `#include "evidence.h"`。
已核查：该文件无任何裁判侧耦合。

### 4.5 `belief/collision.h`（约 95 行）

从 `sim/public_threat_evidence.h` 搬移：`collision_casualty_mask`、`supported_collision_ranks`、
`advance_contact_ranks`、`next_visible_actor`、`PublicThreat`、`visible_flag_threat`。
已核查这六个符号只用到 `Observation` / `OpeningMarks` / `Rules` / `Board` / `gen_piece_moves`。

### 4.6 `belief/capture_ledger.h`（约 319 行）

`sim/capture_ledger.h` 整文件搬移。已核查裁判侧耦合只有两处：`Rng*`（`core/rng.h`，白名单内，保留）
与 `record_flag_resolution(const StepInfo&, int)`（按 6.3 改签名）。

### 4.7 `belief/public_history.h`（约 110 行）

`sim/public_reply_history.h` 的 `PublicReplyHistory` 搬移，但：
- **类改名为 `PublicEvidenceHistory`**，只保留 `Observation` 版 API。
- 三个 `State` / `StepInfo` 版入口不进 `belief/`，按 6.1–6.3 处理。

## 5. 留在 `sim/` 的（及原因）

| 符号 | 文件 | 为什么不搬 |
| --- | --- | --- |
| `replay_initial`、`report_candidates`、`replay_frame`、`replay` | `sim/replay.h` | 吃 `Json` / `State` / `DecisionScorer` |
| `step_with_public_ranks` | `sim/replay.h:146–153` | 推进裁判 `State` |
| `settled_flag_capture` | `sim/public_threat_evidence.h` | 吃 `StepInfo`。保留，并作为 6.3 的取值来源 |
| `visible_intercept` | `sim/public_threat_evidence.h:107` | 它用 `score_move`（strategy）与 `public_flag_finish`（`replay_deadline.h`），**是策略提名函数，不是信念原语**。本票不搬，但**必须在回执里登记为错位，留待后续票移入 `strategy/`** |
| `PublicReplyHistory` | `sim/public_reply_history.h` | 改为薄适配器，见第 6 节 |

搬空后的 `sim/rank_inventory.h`、`sim/capture_ledger.h` **删除文件**，不留空壳、不留注释掉的代码
（ENGINEERING_RULES §4）。`sim/replay.h`、`sim/public_threat_evidence.h` 保留但只剩裁判侧内容，
并改为 include 对应 `belief/` 头。

## 6. 三处精确签名变更

### 6.1 `after_control`

```cpp
// belief/public_history.h
void after_control(const Observation& next);          // 原 body 第一行的 observe(state,kNone) 由调用方完成
```

### 6.2 裁判侧适配器（保持现有 30 个调用点源码不变）

```cpp
// sim/public_reply_history.h
#include "../belief/public_history.h"
#include "../core/state.h"
#include "../observe/filter.h"
namespace jq {
// Referee-side adapter. It projects truth into the public view the belief layer consumes;
// it adds no evidence of its own.
struct PublicReplyHistory : PublicEvidenceHistory {
  explicit PublicReplyHistory(const State& start, bool complete_opening, bool track_captures=false)
      : PublicEvidenceHistory(observe(start,kNone),complete_opening,track_captures) {}
  explicit PublicReplyHistory(const Observation& shared, bool complete_opening, bool track_captures=false)
      : PublicEvidenceHistory(shared,complete_opening,track_captures) {}
  using PublicEvidenceHistory::advance;
  void advance(const State& before,const State& after,const StepInfo& event,const Rules& rules,
               std::optional<bool> flag_capture=std::nullopt);   // 原 body 不变
  void after_control(const State& state) { PublicEvidenceHistory::after_control(observe(state,kNone)); }
  void record_flag_resolution(const StepInfo& event);            // 见 6.3
};
}
```

这样 `tests/` 里现有 ~30 处 `PublicReplyHistory history(state,...)`、6 处 `after_control(state)`
与 `record_flag_resolution(event)` **一行都不用改**。
C2 要用的是 `PublicEvidenceHistory`。
若编译器在某个调用点因两条 `advance` 重载产生歧义，用 `using` 声明或显式限定解决，**不得改调用点语义**。

### 6.3 `record_flag_resolution`

```cpp
// belief/capture_ledger.h
void record_flag_resolution(Move move, Outcome outcome, uint8_t flag_removed_seats, int ply);
// belief/public_history.h
void record_flag_resolution(Move move, Outcome outcome, uint8_t flag_removed_seats);
```

`flag_removed_seats` 是按席位编号的位掩码，第 `s` 位为 1 表示该席本步因 `ExitReason::FlagRemoved` 退场。
`sim/` 适配器负责从 `event.exit_reason[]` 生成它。
belief 侧原来的 `event.exit_reason[contact.defender_seat]==ExitReason::FlagRemoved`
改为 `(flag_removed_seats>>contact.defender_seat)&1u`，其余逻辑不动。

## 7. 检查脚本改动（`tools/check_engineering.py`）

两处，**只加不减**：

1. 第 5 行的目录列表加入 `'belief'`，使 500 行上限与 include 闭包检查覆盖新目录。
2. 第 25 行的触发条件加入 `belief`，让既有 `visit()` 对 `belief/**` 也强制第 3 节的不变量：

```python
if 'strategy' in f.relative_to(root).parts or 'belief' in f.relative_to(root).parts or f.name=='observation.h':visit(f.resolve(),set())
```

不得放宽第 22 行的断言。不得为了通过检查而给 `belief/` 开白名单例外。

`tools/build.ps1` 的 header 自包含探针循环需把 `belief` 加入扫描目录列表
（现为 `core`、`observe`、`strategy`、`sim`）。

## 8. 明确禁止

1. 不改任何棋手行为。`strategy/` 本票**一行不动**；`belief/` 本票**不被 `strategy/` 引用**。
2. 不改规则、常数、默认参数、`Rules` 字段、日志格式、配置、协议。
3. 不新建并行 v2：搬移后原位置必须删除。
4. 不借机“顺手优化”被搬移的函数（包括增量化、缓存、改 BFS）。增量化是 C5。
5. 不动 `ops/CONTINUE.md`（主控维护）。不自行开 C2。
6. 不联网、不装依赖、不改全局配置、不碰 `data/raw/`、`third_party/`、`QIPAN/`、`新建文件夹/`。
7. 不把人谱内容、昵称、账号、本机路径之外的个人标识写进代码、日志、回执或模型上下文。
8. 不宣称阶段完成；回执只写本轮结果、未验证项与已知差异。

## 9. 验收标准

全部可机械验证。任一项未通过即为未通过，不得写“基本通过”。

| # | 验收项 | 判定方式 |
| --- | --- | --- |
| A1 | `belief/` 存在，含 6 个头文件；`sim/rank_inventory.h`、`sim/capture_ledger.h` 已删除 | `git status` / 文件存在性 |
| A2 | `belief/**` 的 include 传递闭包不含 `core/state.h`、`observe/filter.h`、`sim/**` | `tools/check_engineering.py` 通过（已按 §7 扩展） |
| A3 | `belief/**` 全文不出现 `State`、`StateView`、`StepInfo`、`ExitReason`、`Result`、`IdentityVisibility`、`Json`、`DecisionScorer`、`SeatDecision`、`SimulationPolicy` | `grep -rn` 结果为空，回执贴命令与输出 |
| A4 | `belief/` 每个头文件单独可编译（自包含） | `tools/build.ps1` 的 header 探针覆盖 `belief` 并通过 |
| A5 | 全量构建 0 警告（`/W4 /WX`） | `tools/build.ps1` 退出码 0，回执贴尾部输出 |
| A6 | `core_smoke`、`mvp_core` 全部 PASS | 回执贴完整输出 |
| A7 | **黄金日志哈希不变** | 重构前后同种子日志逐字节/哈希一致；回执给出比对方式与结果 |
| A8 | **决策审计数值逐项不变** | `build\decision_tie_audit.exe config\ruleset-selfplay.json <p> 60`，`p ∈ {random, heuristic-all, heuristic-2-all, flag-route}`，四行 JSON 与依据回执 §2 表格**逐字段相同**。这是“纯搬家”的主证据 |
| A9 | 16/16 换隐藏真值隔离 | 固定观察历史、配置、种子、预算，只换隐藏真相，输出逐位不变；贴通过计数 |
| A10 | 全量 `check` 完整输出 | `tools/check.ps1`；若某项工具缺失按既有口径记“未启用”，不得伪造通过 |
| A11 | `ENGINEERING_RULES.md §1` 层序已更正；`decisions.md` 有接口变更记录 | 人工核对 diff |
| A12 | 产品代码净增 ≤ 800 行；单文件 ≤ 500 行；单函数 ≤ 60 行 | 搬移为净零增，新增只有 `core/expect.h`、适配器与 include 行。回执给出 `git diff --stat` |
| A13 | 回执列出“本次删除了什么” | ENGINEERING_RULES §4/§5 |
| A14 | `visible_intercept` 错位已登记 | 回执含该条，并说明留给哪张后续票 |

A7 与 A8 是本票的核心：**只要有一个数字变了，就不是搬家，退回重做。**

## 10. 回执要求

写 `docs/REPORTS/c1-belief-module.md`，按 AGENTS.md §6：

做了什么；A1–A14 逐条（通过/未通过/未验证）；产物路径；未确认项与已知差异；
实测耗时、吞吐、峰值内存（未测就写未测）；本次删除了什么；需要的批准及理由。
`check` 贴完整输出。不得把配置校验通过写成程序运行验收通过。

## 11. 预算与停止

- 单票软上限 90 分钟，80 分钟保存进度与回执。
- 受阻只留一张问题卡：现象、已尝试、所需条件。无新证据不重复同一尝试。
- 触碰第 8 节任一禁止项前停止并报告。
- 遇到第 3 节不变量与“保持调用点不变”冲突时，**不变量优先**，调用点可改，并在回执说明改了哪些。

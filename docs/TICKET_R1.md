# 票 R1 `retire-failed-candidates`：未晋升候选只留标签与回执

用户 2026-12-07 裁定：未晋升的候选棋手从产品目录移除，只保留 git 标签与回执。本票对已有两例执行：`flag-route-learned`（T2a）、`flag-route-bomb-value`（B1-2）。
背景只读：`docs/COMPLEXITY_RULES.md`（尤其 §2 不得精简项）、`docs/REPORTS/b1-bomb-value-b1-2.md`、T2a 回执。

## 先做
- 打标签 `archive/candidate-t2a-learned` 与 `archive/candidate-b1-bomb-value`，指向本票基线（删除前）。回执写明复现方法：检出标签后运行对应 verify。

## 移除（依据待你核实，不符即停）
- B1-2：`strategy/bomb_contact_value.h`；`strategy/flag_objective.h` 的 `bomb_value` 参数与 trade 分支（核对后应与 B1 合并前逐字节一致）；`sim/decision.h`、`sim/main.cpp` 中的开关、策略名与校验；
  `tests/b1_bomb_value.cpp`、`tests/b1_bomb_roots.h`、`tests/b1_bomb_panel.py`、`tests/b1_bomb_preflight.py`、`tools/build_targets/b1_bomb_value.target`；`tests/verify/b1-bomb-value.py` 只删第二段（`--stage2` 及其辅助函数），**保留第一段**（B1-1 测量，K1 verify 依赖其常量）。
- T2a：`sim/learned_policy_file.h`、`strategy/live_policy_input.h`；`sim/decision.h` 的 `learned`／`policy_prefix`／`learned_ranks`／模型参数；`sim/main.cpp` 各子命令的可选模型参数；`sim/header.h` 的 `learned_fingerprint`；`sim/replay.h` 的模型校验；
  `tests/c2_evidence_match.cpp`、`tests/p0_3b_certified_win.cpp` 中的 learned 分支（`--learned-fixtures`／`--learned-roots`）；`tests/t2a_*`；`strategy/public_policy_value.h` 中仅 T2a 使用的 `LiveDistillation`／`JQPV0005` 编码；
  `tools/state.py` 与 `tests/state_gate_test.py` 的 T2a 模型冻结检查及 `docs/review_inputs/t2a-model.bin`（主控已授权改 state 工具此项）。
- `tests/verify/chain-h-h2.py` 依赖 `t2a_panel` 取 T2a 轨迹路径：改为本地常量或只读冻结轨迹，保持该 verify 可运行且结果不变。

## 不得改变（硬门槛）
- 黄金日志 `cb9ae7c4…07bc7d`、四条 C1 审计、C2 与 P0-3b 审计逐字节一致；冻结门禁 11/11；`--live-fixtures` 信息隔离 16/16 两档。
- `tests/verify/` 下 b1（第一段）、chain-h-h1、chain-h-h2、k1、ops1 全部仍退出 0 且关键数不变。
- 其余策略名与行为不变；日志头仅在有模型时才写的字段，删除后旧日志若含该字段须明确拒绝（不得静默忽略）。
- 复杂度棘轮：策略名 11→9、`SimulationPolicy` 开关 8→6，产品行下降；`python tools/complexity.py --ticket r1-retire-failed-candidates` 通过。

## 范围
允许：`strategy/`、`sim/`、`tests/`、`tools/`、`docs/review_inputs/t2a-model.bin`、`docs/REPORTS/`、`ops/tasks/r1-retire-failed-candidates.json`。禁止：`core/`、`observe/`、`belief/`、`config/`、`web/`。
全量 check 带票退出 0。按格式 R 汇报，回执 `docs/REPORTS/r1-retire-failed-candidates.md`，含"本次删除了什么"与净行数。

## 主控裁定（2026-12-07，回应预检问题卡）
1. `tests/chain_h_factors.cpp` 的 `BombRootProbe`／`probe_roots` 模式与 `tests/b1_bomb_roots.h` 一并归档删除；`b1_bomb_opportunity.h`（B1-1 测量）与 `score_posterior`（K1）路径保留。须核实 K1 与 B1 第一段 verify 不调用 `probe_roots`，否则停。
2. H2 的 `t2a_driver` 门禁测的是 T2a 面板写入器本身，随候选归档：从 `tests/verify/chain-h-h2.py` 移除该项与 `t2a_panel` 导入，`t1_driver` 及其余门禁保留；H2 因素数与轨迹封印（632 腿）必须不变。若任何 H2 关键数依赖 T2a 轨迹，停。
3. 回执写明：上述两项门禁已随候选退役，复现方法为检出对应 archive 标签运行原 verify。

## 主控订正（收口）
- 原"不得改变"中"chain-h-h1 …仍退出 0"有误：H1 原验收即因动作解码覆盖与来源留出两项阴性门槛退出 1。正确口径：H1 只允许这两项为假，教师集封印 `2911f0f6…`、913 局、3,319 个 C3 键不变。
- 实施中暴露：`tools/chain_h_sources.py` 硬编码的资料目录已被用户改名（`新建文件夹`→`junq`），重摄取得 0 局并覆盖本机衍生件。主控已改路径、从源重建（逐字节复原），并在 H1 verify 加守卫：封印不符时恢复原件。

# 票 S0 `tactical-search`：全明有界战术搜索（决策时搜索的地基）

背景只读：`ops/CONTINUE.md`、`docs/COMPLEXITY_RULES.md`、`docs/TICKET_C5.md`。

## 依据（主控已核对代码；不符即停）
- 现有精确判定器 `sim/review_endgame.h`（`SearchLimits`、`search_key`、`Solved solve(const State&)`，alpha-beta + 置换表），只适用 ≤6 子；P0-3 的 35,521 个根中 ≤15 子为 0，决胜阶段约 30 子在场。
- `tools/check_engineering.py` 禁止 `belief/`、`strategy/` 传递包含 `core/state.h`；在 `State` 上搜索的代码须放 `sim/`（同 `sim/decision.h` 先例）。日后四暗棋手只能在**采样的假设世界**上调用本搜索，不得取真值。

## 做什么（阶段 1，无人谱、无面板数据）
- `sim/` 新增四席按实际席序的团队零和有界搜索：本队取大、敌队取小；迭代加深；新增全盘 Zobrist 置换键（节点×军衔×席、行动席，并纳入出局状态、步数及无进展计数）；吃子／夺旗威胁优先排序；**确定性节点预算**（不得用墙钟）。主控裁定保留六子 `search_key`、判定器入口和校验原样。
- 叶值只用终局（夺旗、全灭、可动子耗尽等现行规则结算），视界内未决记 0：即"N 手内可证夺旗／可证失旗"搜索，不引入手调评估。
- 可选的"只让相关子参与"剪枝须显式开关并声明其近似性；默认关闭。

## 验收（预登记）
- 与 `sim/review_endgame.h` 在 `tests/full_information_fixtures.h` 全部 ≤6 子夹具上：足够深度时博弈值 100% 一致，所选着属于最优着集合。
- 可靠性：每个"可证胜"结论附反驳检查（对所有敌方应着复核）；0 例错证。
- 性能：节点／秒、各深度 p50／p95 耗时、置换表峰值内存；30 子典型局面在 4／6／8 层的节点数。
- 冻结门禁 11/11；全量 check 带票退出 0；棘轮声明产品行增量并说明理由。
- 阶段 2（同一工人链，合并后另票）：在 T1 冻结轨迹的全明重建根上统计"存在 N 手可证夺旗而未走／走入 N 手可证失旗"，即判断准确度基线。本票不做。

## 纪律
重算力运行一律 `python tools/cpu_lock.py -- <命令>`。不读 data/ 与人谱。

## 范围
允许：`sim/`（仅新增搜索文件，不改现役策略行为）、`tests/`、`tools/build_targets/s0_*.target`、`docs/REPORTS/`、`docs/TICKET_S0.md`、`ops/tasks/s0-tactical-search.json`。禁止其余。
棘轮登记：产品 +241 行用于有界搜索、全盘置换键、证胜复核及终局平分处理。工具 +1 文件、+52 行来自已存在的共享 CPU 锁提交 `c203d44`。
回执 `docs/REPORTS/s0-tactical-search.md`，格式 R。

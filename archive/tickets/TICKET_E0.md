# 票 E0 `arena`：引擎内常驻竞技场（学习系统第一段）

背景只读：`docs/PLAN_LEARNING_SYSTEM.md`、`docs/COMPLEXITY_RULES.md`、`AGENTS.md` §4–§5。

## 依据（主控已核实于 206d9a8，不符即停）
- `sim/main.cpp` 的 `simulate()` 每进程一局、四席同一策略、逐帧写 JSON；`junqi simulate SEED OUT RULES OBS POLICY [PRIOR]`。
- 实测（主控 S0）：`flag-route-belief` 四席，单进程 4.9 局/秒，12 进程 23.6 局/秒；瓶颈为进程启动与 JSON。
- 选着入口：`game_scorer(observation,rules,mode,history,prior)` + `DecisionScorer::choose`；公开历史 `decision_history`。

## 做什么
新子命令 `junqi selfplay-arena`（实现放新文件 `sim/selfplay_arena*.h`；既有 `sim/arena_protocol.h`、`arena_development_turn.h` 是外部仲裁协议，勿混用；`sim/main.cpp` 现 438 行，上限 500，只加分派；不改 `simulate` 行为）：
1. 常驻进程内跑一批对局，`--threads N` 多线程，每局独立种子；同种子同配置结果与线程数无关。
2. **逐席指定棋手**（第一版：现有策略名），支持"候选 vs 基线"的换席配对：同一布局种子把候选依次放到四个物理席位（沿用 C4a／面板口径）。
3. 输出：每局一行紧凑结果（种子、席位分配、结局、手数、截断），可选 `--samples DIR` 写二进制训练样本：
   每个决策的行动席、公开观察编码引用、合法着列表、实选着、各着基线分（T1 打分分解），终局团队结果；格式带版本号与配置哈希，附 Python 读取器与单测。
   样本只含玩家侧可见信息；裁判真值只在独立的私有字段（供将来特权评论家用），默认不写。
4. 支持开局布局源：生成器（默认）或给定布局文件列表（为将来 2,183 精选布局准备，本票只做接口与单测）。

## 验收
- 吞吐：T1 四席 ≥100 局/秒（12 线程，本机），报告 1/6/12 线程曲线与峰值内存。
- 一致性：抽 200 个种子，arena 与 `simulate` 同策略同种子的结局与手数逐局一致。
- 隔离：样本写入路径换隐藏真值 16/16 一致（阳性对照 16/16 可识别）。
- 冻结门禁 11/11，黄金日志与 C1 审计逐字节，全量 check 带票退出 0；复杂度在票中声明增量（产品行、策略名不增）。

## 范围
允许：`sim/`、`tests/`、`tools/build_targets/`、`docs/REPORTS/`、`docs/TICKET_E0.md`、`ops/tasks/e0-arena.json`。禁止：`core/`、`observe/`、`belief/`、`strategy/`、`config/`、`web/`。
按格式 R 汇报，回执 `docs/REPORTS/e0-arena.md`。

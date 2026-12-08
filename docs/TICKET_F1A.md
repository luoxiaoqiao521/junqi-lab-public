# 票 F1a `f1-positions`：全明局面采样、特征与对称（课程第 1 段·数据）

先读：`docs/PLAN_CURRICULUM.md`（约定不得改）、`docs/COMPLEXITY_RULES.md`。

## 依据（主控已核对代码；不符即停）
- 可见度已有：`observe/filter.h` 的 `IdentityVisibility { OwnAndPublic, AllyAndPublic, AllIdentities }`；`sim/config.h` 的 `match_observation_config(text,rules,visibility)` 由暗棋配置派生双明（`four-dual-derived-1`）与全明（`four-full-derived-1`）。
- 竞技场 `sim/selfplay_arena.h` 第 72 行把可见度写死为 `OwnAndPublic`。
- 人谱重演：913 局封存教师集（`data/derived/chain-h/`，SHA `2911f0f6…`）经 `tests/chain_h_factors.cpp` 逐手重演并持有真值 `State`。**J1 正在用 chain_h_* 文件，本票只 include 复用，不改它们。**
- TS：`sim/tactical_search.h` 的 `analyze(root,rules,Limits{depth,nodes})`，`Analysis.value` 为 +1 第 0 队、−1 第 1 队、0 未决。

## 做什么
1. 竞技场加 `--visibility own|ally|all`（默认 own，行为逐字节不变），传给 `match_observation_config`。
2. `sim/f1_features.h`：按计划 §3 的特征 v0，从 `State` 计算 ≤256 个 float；特征模式哈希（名称与顺序的哈希）常量化。只读 `State`，不得被 `belief/`、`strategy/` 包含。
3. 座位轮转：先实现并单测棋盘节点置换（轮转 2 位：席 k→k+2，队不变）。若能同时证明轮转 1 位的置换使规则不变，也给出；不能就只交 2 位。单测：置换后合法着集合一一对应、对局逐步结果一致。
4. 样本写出（小端二进制，格式 `JQVS0001`，主控定，不得改）：
   头：魔数 8 字节、u32 特征数 F、u64 特征模式哈希、u32 行数。
   行：float32×F 特征；float32 第 0 队得分（1／0.5／0）；int16 距终局手数（截断为 −1）；int8 TS 证（+1／−1／0，未计算为 0）；u8 阶段档（在场子数÷5）；u32 布局族号；u8 来源（0 人谱、1 自对弈）；u8 行动席；u16 手数。附 Python 读取器与往返单测。
5. 两个数据源：人谱 913 局每 4 手取 1 → `data/derived/f1/`（本机，只出聚合）；全明自对弈（竞技场 `--visibility all`、`--prior` 显式）→ `build/f1/`。
   TS 证只在便宜时算（例如 depth 4、节点 5 万），记录预算；超预算记 0。

## 验收
- 默认可见度下竞技场与改前逐字节一致（同种子对局）；冻结门禁 11/11；全量 check 带票退出 0。
- 特征：同一 `State` 逐字节可复现；对称单测通过；模式哈希写入样本头。
- 数据：人谱样本数、族数；自对弈局数与样本数；TS 证覆盖率与耗时；全部只出聚合。
- 棘轮在票中声明产品行增量。重算一律 `python tools/cpu_lock.py -- <命令>`。

## 范围
允许：`sim/selfplay_arena.h`、`sim/f1_features.h`、`sim/f1_symmetry.h`、`tests/f1a`、`tools/build_targets/f1a_positions.target`、`docs/REPORTS/f1a-positions.md`、`docs/TICKET_F1A.md`、`ops/tasks/f1a-positions.json`。
回执 `docs/REPORTS/f1a-positions.md`，格式 R。

## 本轮采样口径

- 两源均在实际走子前采样，手数从 0 开始，每 4 手取 1；原位和旋转 2 席各一行，共用族号、结果与 TS 证。旋转 1 席只验证规则对称。特征前 24 列为第 0 队、再第 1 队的原始在场军衔计数，队内按 `core/types.h` 顺序。
- 旗距冻结当前阻挡，走空点后抵达目标旗，封顶 8；按工兵、排长至团长、旅长至司令、炸弹分档。护旗统计道路相邻的友方普通子与雷。威胁计下一手能移除的不同目标，含同消。
- TS 只跑原位且在场子数 ≤12 的局面，深度 4、每根 5,000 节点；超预算、和或未证均写 0。人谱 TS 用各局重演的实验规则计算。截断以 0.5 作中点并保留剩余手数 −1，供读取端识别。
- 全明短跑使用种子 1800000–1800023、每 4 个连续种子一个整体留出块，族号 `0x80000000 + seed // 4`；四席 `heuristic-all`，显式 `--prior none`。人谱沿用冻结教师集族号。
- 旧 `--samples` 写入 JQARENA1，读取器只接受暗棋观测；双明和全明运行拒绝该参数。全明局面用本票的 JQVS0001 入口采集。
- 验收入口为 `python tools/cpu_lock.py -- python tests/f1a/run.py <fixtures|human|selfplay|frozen>`，数据可加 `--name repeat` 写独立复算。竞技场对照需用同一编译选项在改前提交 `1e1f450` 的树里构建 `sim/main.cpp`，把对照程序放到 `build/f1/baseline.exe`。
- 产品代码棘轮增加 195 行，用于 F1b 必需的裁判侧特征、四席旋转及全明竞技场采样入口。

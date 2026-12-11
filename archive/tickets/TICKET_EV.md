# 票 EV `ev-evaluator`：共用评估器（一条命令、两份配置、固定报告）（票书格式 2）

课程阶段：第一阶段，四人全明，底座 v3 移植。今天 8 张票各写各的采集器、续局循环和统计（约 7,800 行），而被测改动都很小；每轮约 50 分钟里 25～30 分钟不是算力。本票把 FX、SA、BC、IB 已有的测量代码合并成一个共用评估器：输入两个"臂"（底座＋一组可选覆盖规则），输出固定报告。参照国际象棋 Stockfish 的 Fishtest：同一框架测所有改动、先筛后确认、序贯停止。不改棋手、不改缺省。

## 依据

- IB 的覆盖接入方式（v3 选着后由规则覆盖）「const auto next=intruder_guard::pick(observation);」：`tests/ib/match.cpp:62`。
- 产品中的覆盖与证明优先次序「if (chosen && (proof || guard)) m=full ? intruder_guard::select(observation,guard,m,proof ? full_proof_move(s,rules) : std::nullopt) :」：`sim/main.cpp:88`。
- 共用的原生 v3 阵容，会话预算参数 1000「players[seat]=std::make_unique<v3::Player>(PrivateSessionInit{seat,rules,order,1000});」：`tests/v3m/native.h:30`。
- 现有测量只用 6 条并行通道「"lanes": 6,」：`tests/ib/formal.json:6`。
- 原生打印 本机核数：`build/dispatch/ev-machine.txt`（nproc=12）。
- 原生打印 IB 回执与原始记录（小试与正式的逐根、整局结果及其 SHA-256）：`archive/reports/ib-intruder-bomb.md`、`build/ib/roots.jsonl`、`build/ib/whole.jsonl`。
- 四席两队，对家同队「inline int team_of(int seat) { return seat & 1; }」：`core/types.h:25`。

## 诊断

- 机制（评估器）：轮次慢在每票重写采集器与统计——8 张票约 7,800 行一次性测量代码、只用 4～6 条通道；证据见 `build/dispatch/ev-machine.txt` 与各票 `tests/*` 行数。
- 机制（首筛规则）：IB 正式记录按时机分层（`build/ib/why.py`，输出 `build/ib/why.txt`）——侵入后第一次应对炸 +5.14 [3.64, 6.51]，之后在远离我旗处炸 −1.51 [−2.38, −0.56]，之后在我旗附近炸 +4.09 [1.81, 6.69]；广义规则的零均值来自这两类相互抵消。该分层是在正式数据上事后做的，只作假设，由 EV 首筛在新种子上检验。

## 待测

- 并行通道从 6 提到 11 后的实际吞吐与内存峰值：第 1 步测。
- 序贯停止在 IB 正式记录上的回放：各假设会在第几次查看时停下、省多少算力：第 2 步测。

## 设计选择

- 臂（arm）＝底座（v3-native）＋有序的覆盖规则列表（如 `proof_full`、`intruder_bomb`），每条规则是"观察 → 可选着法"的函数，按列表顺序第一个给出着法者胜出（证明优先）。规则注册在 `tests/ev` 里；产品已有的规则调用产品函数，不复制规则逻辑；只在评估器里存在的试验规则（筛选用）也注册在这里。
- 模式：`divergence`（处理队每次决策，两臂着法不同即为根，配对续局：heuristic-3-all K 次、v3 一次）、`whole`（整局配对，四席轮换，处理队两席用处理臂）、`panel`（症状面板：规则出手数、P17 吃子回击数、P18 侵入机会数，由对局记录计数）。
- 运行：`python tests/ev/run.py <config>`，配置写明两臂、模式、种子段、K、通道数（缺省 核数−1）、阶段（screen／confirm）与预登记的假设与子集。screen 阶段输出各假设的正式半宽**预测**后停止；confirm 阶段按预登记的分组序贯边界（4 次查看，O'Brien–Fleming 型；"排除 0"与"落在 ±δ/2 内"两种停止）运行。统计按布局聚类。
- 输出固定格式的报告（Markdown 表＋JSON），同一字段名用于所有票。

## 裁定（2026-12-11，第 0 步问题卡后）

1. IB 回执已归档到 `archive/reports/ib-intruder-bomb.md`（依据已改）。
2. 分歧模式按 IB 的口径：四席都走底座臂形成基准轨迹；在配置的处理队（缺省两队都算）每次决策时计算处理臂的着法，不同即为根并做配对续局；相同的"可出手但同着"只计数进面板（出手机会数／实际改着数）。
3. 复现验收：处理队＝两队、处理臂＝`intruder_bomb`、IB 小试种子段——评估器的实改根须与 IB 记录的 847 个实改根逐条相同（队、根次序、两臂着法、续局终局），可出手总数（含 289 个同着）相同；整局 160/160 逐条相同。IB 记录中 10 个只命中 P18 定义的根不在复现范围（属探针的另一种根定义，由 `intruder_bomb_first` 的筛选覆盖）。

## 小规模试验

单位：分歧点为每根的团队得分配对差（百分点）；整局为每局团队得分差（百分点）。δ：分歧点 3、整局 1。"明确"＝区间不跨 0 或整体落在 ±δ/2 内。本票的小试即第一次使用：用评估器 screen 阶段筛一条试验规则"只在侵入后第一次应对时炸"（P18 收窄版，评估器内注册），不超过 10 分钟持锁，**预测**正式分歧点与整局半宽，然后**停票**汇报；正式确认另由主控决定。

## 约束

须守 C14（覆盖规则不做非终局叶值搜索；证明优先）、C20（规则只用决策时观察）、C12（冻结 Python v3 不改）。不改 `sim/`、`private/`、`tests/ib`、`tests/bc`、`tests/sa`、`tests/fx`（可包含或复制）。缺省选着、练习台、黄金日志、C1 逐字节不变。Python 只做统计与调度，不写规则。

## 做什么

0. 核依据；读 `tests/ib`、`tests/bc`、`tests/sa`、`tests/fx`、`tests/v3m/native.h`。
1. 评估器 C++ 与 `run.py`；通道数与结果无关的测试（1 条与 11 条通道逐条相同）；吞吐与内存。
2. 复现：用 IB 小试的种子段与种子派生，评估器的逐根配对结果与 `build/ib/roots.jsonl` 逐条相同，整局与 `build/ib/whole.jsonl` 逐条相同；对 IB 正式记录回放序贯停止。
3. 第一次 screen（见小规模试验），停票。
4. `docs/EVALUATOR.md`：一页用法（如何注册规则、写配置、读报告）。

## 验收（预登记）
1. 复现：两份 IB 记录逐条相同（不能相同则问题卡说明差在哪）。
2. 通道数改变不改变任何结果。
3. 带票 Fast 与全量检查退出 0；未通过或不确定须写复盘。

## 结构变化
- 关键席：处理臂只用于处理队的两席；另一队用底座臂。
- 淘汰席、碰撞／吃子／亮旗：沿用核心规则；不亮旗档。
- 缓存冷／热：不引入缓存。

## 门的盲区
- 评估器不降低续局噪声，也不产生假设；新类型的分析（如分项回归）仍需另写。
- 只覆盖全明顺时针档；四暗另票扩展。

## 范围
`tests/ev`、`tests/verify/ev-evaluator.py`、`config/ev-screen-ib-first.json`、`docs/EVALUATOR.md`、`docs/TICKET_EV.md`、`docs/REPORTS/ev-evaluator.md`、`ops/tasks/ev-evaluator.json`。
重算经 `python tools/cpu_lock.py -- <命令>`。

# 票 F1b `f1-value`：局面评估的训练与推理（课程第 1 段·模型）

先读：`docs/PLAN_CURRICULUM.md`（约定不得改）、`docs/TICKET_F1A.md`（样本格式 `JQVS0001` 的唯一定义）、`docs/COMPLEXITY_RULES.md`。

## 依据（主控已核对；不符即停）
- 训练环境：隔离 venv `D:/junqi-lab/build/venv-train`（torch 2.4.1 + torch-directml 0.2.5，轮子哈希在 `build/wheels/SHA256SUMS`）。不另装依赖；需要时先报主控。
- 现有 JQPV 模型族（`strategy/public_policy_value.h`）是玩家侧策略价值，与本票无关，**不要复用或修改**。

## 两段，同一工人做完
**F1b-1（与 F1a 并行，不需真数据）**：
1. `experiments/f1/`：读 `JQVS0001`、按布局族留出切分、训练 MLP 256→128→64→1（以实际 F 为输入宽度）、输出权重 `JQVE0001`（头含特征模式哈希、训练清单 SHA-256）。可用合成样本自测。
2. `sim/f1_value.h`：C++ 加载 `JQVE0001` 并推理，确定性 float32；拒绝模式哈希不符的权重。
3. 基线：只用"双方子力差"特征的逻辑回归，同一切分。
4. 单测：Python 与 C++ 逐样本差 ≤1e-5；时延 P50／P99（目标 P99 ≤50 µs）。

**F1b-2（F1a 合并后）**：用 F1a 的人谱样本训练第 0 代 V0，评测（预登记）：
- **主门**：留出族上 V0 对数损失 < 子力基线，族 bootstrap 95% 区间不含 0。
- 报告：按阶段档的校准表；TS 已证局面上方向一致率；≤6 子夹具（`sim/review_endgame.h`）方向一致率；自对弈留出上的对数损失。
- 不过主门就停：说明特征 v0 不够，汇报即可，不得调参救门。

## 纪律
训练与重算经 `python tools/cpu_lock.py -- <命令>`（GPU 训练同样入队，避免与评测抢机器）。人谱衍生数据与权重只在本机（权重若由人谱训练，放 `data/derived/f1/`，不入库）。

## 范围
允许：`experiments/f1`、`sim/f1_value.h`、`tests/f1b`、`tools/build_targets/f1b_value.target`、`docs/REPORTS/f1b-value.md`、`docs/TICKET_F1B.md`、`ops/tasks/f1b-value.json`。
回执 `docs/REPORTS/f1b-value.md`，每段格式 R。

## F1b-1 实现登记（真实样本训练前）
- `JQVE0001` 小端：魔数 8 字节、u32 F、u64 模式哈希、32 字节训练清单 SHA-256。三层依次写按输出行排列的 float32 权重及偏置，各隐藏层 ReLU，输出 sigmoid。加载方同时提供期望特征宽度和哈希。
- CPU float32 固定种子 120805、4 线程、Adam 12 轮、学习率 0.001、批 1024、BCE。基线使用两队在场子数差 ÷50，全部军衔等权；同一训练切分独立拟合一维逻辑回归。
- 各来源独立对族号排序后以种子 120805 置换，留出向上取整 20% 且至少 2 族；人谱训练只用其余族。主门比较逐样本平均 log loss，按留出族有放回重抽 10,000 次（种子 120806），区间取差值 V0−基线的 2.5%／97.5% 分位数。
- 棘轮产品代码额度 +92 行，用于能拒绝不匹配模式及损坏权重的独立推理头。
- 合成验收入口：`python tools/cpu_lock.py -- D:/junqi-lab/build/venv-train/Scripts/python.exe -X utf8 tests/f1b/verify.py`，先经本票全量检查构建 `build/f1b_value.exe`。

# 共用评估器

EV 用于顺时针、不亮旗的四席全明自对弈。两个臂各由 `v3-native` 和有序的覆盖规则组成。原生棋手接收观察与公开事件。覆盖规则在底座选着后执行，列表中第一条给出着法的规则胜出。

## 注册规则

在 `tests/ev/overrides.h` 的 `registry` 添加规则名和函数。函数接收当前 `Decision`，返回 `std::optional<Move>`。决策输入来自 `Observation`、显式 `Rules` 与公开事件导出的首应对机会。沿用核心合法着和结算，终局证明之外的覆盖规则不做叶值搜索。`proof_full` 必须排第一，它从全明观察重建局面并调用产品证明。`intruder_bomb` 调用产品炸弹规则，`intruder_bomb_first` 按 IB H2 的到达、首应对与末个合法炸弹着口径取着。`intruder_bomb_first_or_near` 先取同一首应对，随后在产品炸弹着的目标距区域军旗 0–2 步时取着。旗距沿用 IB 的冻结阻挡口径，无旗记 −1。

## 配置和执行

以 [首筛配置](../config/ev-screen-ib-first.json) 为例。分别在 `arms.base` 和 `arms.treatment` 写明底座与 `overrides`。每个模式指定连续种子起点和布局数，`k` 指每根同随机流的 heuristic 配对次数。

| 模式 | 采集 |
| --- | --- |
| `divergence` | 四席底座轨迹，`teams` 默认两队。两臂实际分歧才续局，记录 K 对 heuristic 和一对 v3。v3 续局在根之后沿用底座臂。 |
| `whole` | 每布局和先手共轮转四次，`team` 指定处理队。比较本队两席用处理臂与所有席用底座臂。 |
| `panel` | 基准轨迹的症状计数，`teams` 默认两队。含处理臂规则机会、实改、P17 可被回击的吃子、P18 首应对可炸机会。 |

每个计分模式至少登记一个假设，指定 `id`、`mode`、`subset` 和 `delta_pp`。分歧子集支持 `all`、`first_response` 和 `senior`（军长、司令），整局用 `all`。`screen` 要求 `screen_seconds`（最多 595 秒）和每个假设的 `formal_layouts`（预测沿用本次 K）。单个比较可在顶层写 `arms`、`modes` 和 `hypotheses`，同一次筛选多个比较时把这些字段放入有独立 `id` 的 `comparisons` 条目，共用总时限。`confirm` 用四个等长布局批次，须给出四的倍数。通道缺省为逻辑核数减一，最少一条，可在配置或命令行指定。

```powershell
python tools/cpu_lock.py -- pwsh -NoProfile -File tools/build.ps1
python tools/cpu_lock.py -- python tests/ev/build.py
python tools/cpu_lock.py -- python tests/ev/run.py config/ev-screen-ib-first.json
```

## 看报告

默认输出到 `build/ev/<配置名>/`，可用 `--output` 指向新目录。JSONL 按种子顺序保存配对和指纹，`report.md` 汇总，`report.json` 另含胜、和、负、截断转移和识别界。计分以百分点表示，以原布局聚类，保留零根布局。截断配对允许未知分数取 0–100，区间同时计入该识别界。症状表的出手率用实改数除以比较决策数。

统一分层按首应对／其后、侵入棋子军衔、v3 原着、旗距，以及时机与旗距的交叉项报告改着数和分歧续局的描述性均值。整局分层报告改着数。位置表含种子、轮转、着数与旧新着。复放时以同一配置和新输出目录把对应模式的 `first_seed` 改成该种子、`layouts` 改为 1，在返回的 JSONL 定位轮转及着数。

首筛按预计正式布局数缩放聚类噪声，保留观测到的截断识别界。按各模式分配的时限可留下完整种子的前缀，报告并列实采与计划布局数。正式确认在 25%、50%、75%、100% 布局处查看，按假设分摊 α，用 O’Brien–Fleming 型临界值和四次查看的联合上界校准。区间排除零或整体进入 ±δ/2 时停止对应假设，同一模式可以在所有假设都停止时提前结束。v3 续局为辅助读数。计时与通道数单独写入 `runtime.json`。

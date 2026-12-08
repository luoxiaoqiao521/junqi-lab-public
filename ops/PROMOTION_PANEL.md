# 晋升面板保留与使用记录

`promotion-panel-seeds.json` 是冻结的确认布局族清单。每次启动任何候选在该面板上的评测，先向 `promotion-panel-uses.jsonl` 末尾追加一行 JSON，登记 UTC 日期、唯一使用 ID、候选指纹、规则档和当时的结果状态。结束后追加结算行，并关联同一使用 ID。终止、中断或无结论的评测同样保留。一次评测只计一次，使用 ID 以启动行去重。原记录只追加。

启动行示例为 `{"date":"2027-01-01","use":"promotion-0001","candidate":"<sha256>","profile":"dark","result":"started"}`。结算行沿用这五个字段，将 `result` 记为结果摘要或报告相对路径。记录需写明一档或两档，回执须给累计使用次数及本次之前已看的先验次数，作为 EVAL_PLAN 的多重比较依据。若一个候选在看过面板后继续训练或被替换，后来的测试是新的使用。

日常筛选使用 `iteration-panel-seeds.json`。T0 只校准迭代面板，晋升日志初始化为零行。晋升和训练的边界仍以 `docs/EVAL_PLAN.md` 及当期票书为准。

晋升判断按 [EVAL_PLAN](../docs/EVAL_PLAN.md) 的「发布晋升」条执行（预先选定收益、最小效果、风险容忍与计算上限，综合评审）。
样本量参考 [T0](../docs/REPORTS/t0-measurement-power.md)：每档 309 块对真实 5pp 差约有 80% 功效。

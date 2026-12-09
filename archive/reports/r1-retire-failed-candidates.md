# R1 退役未晋升候选

两个归档标签在删改前指向票据基线 `1befaed0f292a84d58c7b2c7335d5b2a582d5c05`。`ops/state.json` 由主控合并时刷新。

## 本次删除了什么

- B1-2 暴露与接触估值、策略名、CLI 接线、冻结候选验证第二段及测试构建目标退役。`BombRootProbe` 和 `--root-probe` 随候选归档，B1-1 炸弹机会计量和 K1 `--seat-posterior` 路径保留。`strategy/flag_objective.h` 与 B1 合并前 Git blob `44f853af9f75b69cfb2146c7c029c3a41d12c0c4` 一致。
- T2a 策略名、模型参数、输入、`JQPV0005` 编码、夹具及模型状态门禁退役。共享的公开碰撞记录仍供现役策略价值编码使用。普通日志头继续按原格式写入，含 `learned_policy_hash` 的回放明确拒绝。
- H2 的 `t2a_driver` 随候选归档，`t1_driver`、因素比较和 632 腿封印保留。
- 删除 13 个跟踪文件，含 1 个二进制模型。回执以外的文本净减 1,195 行，其中产品代码净减 211 行。策略名 11→9，`SimulationPolicy` 布尔开关 8→6，工具行数 16,280。

## 顺带修复的门禁漂移

删改前的 OPS1 verify 用时 216.996 秒，退出 1。仅 `per_ticket` 失败，原因是历史范围基线纳入了四处后续已提交的受保护文件变更。按主控裁定，`check_scope.py --head <commit>` 读取指定提交的范围差分，OPS1 用 `--head 455247c` 锁定原验收提交，默认实时范围检查继续检查当前工作树。范围夹具验证了历史比较忽略暂存差异，同时拒绝提交中的越界路径。

## 归档复现

使用本机冻结资产，在对应标签检出后运行 `pwsh -NoProfile -File tools/build.ps1`。以下历史命令的完整复跑未在本轮执行。

- `archive/candidate-b1-bomb-value`：`python -B tests/b1_bomb_preflight.py` 恢复 B1-2 根探针与隔离门禁。用保存的候选面板运行 `python -B tests/verify/b1-bomb-value.py --stage2`，机制门槛的历史负结果对应退出 1。参见 [B1-2 回执](b1-bomb-value-b1-2.md)。
- `archive/candidate-t2a-learned`：`python -B tests/verify/chain-h-h2.py` 恢复 `t2a_driver` 门禁。`build/p0_3b_certified_win.exe --learned-fixtures <RULES> <PRIOR> docs/review_inputs/t2a-model.bin` 复验候选隔离，`python -B tests/t2a_train.py --validate` 使用本机冻结输入复验留出指标。参见 [T2a 回执](t2a-distill-v3.md)。

## 验收

- `pwsh -NoProfile -File tools/check.ps1 -Ticket r1-retire-failed-candidates` 退出 0，用时 255.626 秒，发布包 2,379,776 字节。四条 C1 审计逐字节一致，合并 SHA-256 为 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。完整输出见 `build/r1-retire-failed-candidates/full-check.log`。
- R1 专用 verify 五项通过，含两个退役策略名、回放字段拒绝和普通回放。黄金日志 SHA-256 为 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。R1 scope、复杂度及 9 个状态门禁单元测试通过。
- B1-1 verify 退出 0，用时 127.675 秒。1,545 局聚合统计与删改前逐字段一致，出炸选择率差 −20.9258 pp，冻结门禁 11/11。分析 9.249 秒，约 167.04 局/秒，Python 峰值工作集 59,322,368 字节。
- OPS1 verify 退出 0，用时 256.457 秒。6 项门禁全通过，冻结门禁 11/11，C1 篡改对照正确拒绝。构建发现报告 13 项定义，减少的 1 项为 B1-2 目标。各 verify 聚合结果见 `build/r1-retire-failed-candidates/verifies.jsonl`。

## 验收问题卡

- H1 verify 用时 127.871 秒并退出 1，冻结门禁仍为 11/11。四个配置来源入口仅两个存在，当前重摄取选出 0 局教师样本、1,173 个 C3 接受键。原封印为 913 局、3,319 个 C3 接受键，教师集 SHA-256 为 `2911f0f6adef900b8f9b85567c718534eae5749a947bb4b8316835f7a3774a6c`。
- 本轮直接运行 H1 verify 前没有备份。该入口在比较封印前将两个本机衍生件替换为本次结果。恢复需要原来源或能通过原封印的本机副本。已查现有工作树和项目构建缓存，未找到该字节长度的副本。H1 重摄取 7.949 秒，Python 峰值工作集 103,481,344 字节，完整进程树峰值未测。
- H1 原验收亦因动作解码和来源留出门禁退出 1。R1 票要求 H1 延续退出 0，需要主控裁定验收口径。参见 [H1 原回执](chain-h-h1.md)。
- H2 verify 用时 122.629 秒并退出 1。632 腿封印、T1 写入、两档 16/16 隔离和冻结门禁通过。使用当前 0 局教师集的因素计数偏离原 913 局基准。K1 verify 用时 0.757 秒并退出 1，其输入入口要求 913 局教师盘面。本轮未重新得到 K1 指标。
- R1 全部验收未通过。分支保留已暂存实现，待恢复教师集并裁定 H1 门槛后复验 H1、H2 和 K1。QQ 兼容性、浏览器视觉与独立拓扑未验证。

## 主控收口（2026-12-07）

- 衍生件复原：H1 来源表中的资料目录已被用户改名，导致重摄取 0 局。主控把路径改为现名后从源重建，教师集 SHA-256 `2911f0f6…` 与 913 局、3,319 个 C3 键逐字节复原；复原前已备份当时的 `data/derived`。
- 守卫：H1 verify 在重摄取封印与既有封印不符时恢复两份封存件后再判失败。负例（临时指回旧目录名）退出 1，两份封存件 SHA-256 前后一致。
- 复验：H1 退出 1，仅原有两项阴性门槛为假（与原验收一致，票书原要求已订正），确定性重摄取为真；H2 退出 0；K1 退出 0，人谱联合 − 独立 −0.01531 与合并时一致。
- 棘轮：产品行 9939→9728，策略名 11→9，开关 8→6；范围检查通过。全量 check 见下一行。
- 全量 `check.ps1 -Ticket r1-retire-failed-candidates` 退出 0，262.9 秒；黄金日志与 C1 审计逐字节一致。峰值内存未测。

# 票 TR `tr-truncation-label`：实验截断不得当作和棋标签进入训练

来源：外部评审（2026-12-10），主控已对照现码确认。"没算完"不是"和棋"的证据。历史 F1a 两来源无截断，旧 V0 不受影响；本票堵住共用入口，防新数据带入。

## 依据（主控核对；不符即停）
- 采样把非胜非负（含实验截断 `Truncated`）一律写成 `score=0.5`：`tests/f1a/positions.cpp:53`；截断另记 `remaining=-1`：`tests/f1a/positions.cpp:55`。
- F1b 训练入口直接用 `score` 作标签，未按 `remaining` 排除截断：`experiments/f1/train.py:50`。
- 现有测试要求截断行分数为 0.5：`tests/f1a/run.py:133`。
- 共用读取器只校验 `remaining >= -1`：`experiments/f1/samples.py:32`。

## 约束
- 直接相关：C18（本票落实）。相关须守：C17（本票不把 V0 用作价值）、C19（不改旋转）。路径命中但与本票无关：C02、C09、C12、C13。

## 做什么
1. `experiments/f1/samples.py` 增一个函数，返回只含 `remaining >= 0` 的行与被排除的截断行数；所有训练与评估取标签处改用它（至少 `experiments/f1/train.py`），并在输出中报告被排除行数。
2. 文件格式与采样器不改（`remaining=-1` 仍是截断标记，旧文件可读）；`tests/f1a/run.py:133` 的断言保留为"格式往返"，另加断言：经新函数后截断行被排除、不进入标签。
3. 加一个负例：人为构造含截断行的样本文件，训练入口的标签数组中不得出现它们（"故意弄坏"验证：去掉过滤后该测试必须失败）。

## 结构变化／门的盲区
非行为票，不适用。

## 验收（预登记）
- 新测试通过，且临时撤掉过滤时该测试失败（回执写明撤掉过滤的那次运行结果）。
- 现有 F1a／F1b／FD 测试不变通过；带票 `-Fast` 与全量检查退出 0，黄金日志与 C1 不变。
- 旧 V0 训练数据重跑标签数组逐字节不变（因其无截断行）。

## 范围
`experiments/f1/samples.py`、`experiments/f1/train.py`、`tests/f1a`、`docs/TICKET_TR.md`、`docs/REPORTS/tr-truncation-label.md`、`ops/tasks/tr-truncation-label.json`。
人谱原谱、昵称、文件名不得进入日志、回执或对话。

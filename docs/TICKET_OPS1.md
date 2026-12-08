# 票 OPS1 `token-lean-protocol`：让每张票更便宜、可并行、合并零阅读

背景先读：`docs/HANDOFF_COORDINATOR.md`、`docs/decisions.md` 2026-12-07 各条。本票**不动产品代码**。

| 项 | 值 |
| --- | --- |
| 允许修改 | `tools/`、`tests/`、`ops/`（`ops/state.json` 除外）、`docs/DISPATCH_TEMPLATE.md`、`docs/REPORTS/ops1-protocol.md` |
| 禁止修改 | `core/ observe/ belief/ strategy/ sim/ config/ web/ public_sdk/`；`docs/decisions.md`、`docs/BACKLOG.md`、`ops/CONTINUE.md`、`ops/state.json`（主控专用） |

## 要做的六件事

1. **每票一个任务文件**：`ops/tasks/<票号>.json` 取代单一 `ops/task.json`；`tools/check_scope.py --ticket <票号>`。
   现有 `ops/task.json` 迁入该目录后删除；`tools/state.py` 同步改读法。
2. **主控专用文件由检查强制**：上表"主控专用"四个文件在任何票的 scope 里都不得出现（硬拒，不可被 `allowed` 放行）。
3. **构建目标自动发现**：新增目标改为在 `tools/build_targets/` 下放一个文件，不再编辑 `tools/build.ps1`。现有目标迁入，构建产物不变。
4. **每票自带验证命令**：约定 `python tests/verify/<票号>.py`，退出码即门槛，最后一行打印一行 JSON（gates、关键数、哈希）。
   提供共享函数 `frozen_gates()`，一次跑完四条 C1 审计、C2 与 P0-3b 夹具、黄金日志，给出逐项结果。为本票自己写一个 verify。
5. **并行 worktree 的本机资产**：`build/private/grandmaster_v3.py`、`data/derived/c3-human-layout-prior/` 等被忽略的本机资产在新 worktree 里不存在。
   写 `tools/worktree_assets.py <worktree路径>`，以只读联接方式挂入并核对哈希；在一个临时 worktree 里实测：构建通过、`frozen_gates()` 通过、
   一局对 v3 的对局能跑完。跑完删除临时 worktree。
6. **派单与回报格式**：更新 `docs/DISPATCH_TEMPLATE.md`：派单消息 ≤5 行（票文件路径、分支、worktree、"按格式 R 汇报"）；
   格式 R ≤15 行：结论、门槛逐项、关键数、与票的偏差、待决问题。

## 验收

| # | 项 |
| --- | --- |
| A1 | `python tests/verify/ops1.py` 退出 0，JSON 摘要含六项各自的判定 |
| A2 | `frozen_gates()` 全部通过；故意改坏一条基准能被抓到（正反例） |
| A3 | 主控专用文件出现在任一票 scope 时 `check_scope.py` 退出 1（正反例） |
| A4 | 构建迁移后全部既有可执行文件逐字节或功能等价（说明用哪种口径）；全量 `check` 退出 0 |
| A5 | 临时 worktree 实测三项通过，且已清理 |
| A6 | 产品目录零 diff |

按格式 R 汇报。按「假定票里有错来执行」：与现状不符就标出来并停止。软上限 120 分钟。

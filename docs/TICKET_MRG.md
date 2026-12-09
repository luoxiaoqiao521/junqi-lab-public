# 票 MRG `mrg-tools`：把合并、锁时长与票书依据检查做成工具

来源：[复盘 2026-12-09](REPORTS/retro-20261209.md) 根因 1、3、4。只做工具，不改产品代码、不改 `tools/agent_lint.py`、`tools/check.ps1`、`tools/fast_check.py`、`tools/run_job.py`（CA 分支在改，避免冲突）。

## 依据（主控核对；不符即停）
- 合并链事故见 `docs/decisions.md:560`。记忆规则 merge-chain-safety 要求先查外来提交，删除前检查祖先关系。
- 工作树删除丢产物与删除活跃工作树见 `docs/REPORTS/retro-20261209.md:31-34`。
- 复杂度额度漏接受见 `docs/REPORTS/retro-20261209.md:36`，补接提交 `3388f98`。
- 锁占用规则见 `docs/decisions.md:572`。开票基线的锁入口和命令执行见 `tools/cpu_lock.py:52`、`tools/cpu_lock.py:90`。
- 票书强制节见 `docs/DISPATCH_TEMPLATE.md:37-44`。

## 做什么
1. `tools/merge_ticket.py <票号> --expect-main <sha>`，按序执行，任一步失败即停并打印已完成到哪一步，可重入：
   1. main 头须等于 `--expect-main`（主控先看过 `git log`），否则拒绝（防其他会话的外来提交）。
   2. 票的工作树上没有存活工人：查 `muyu orchestration worker-list` 中该工作树路径的 `liveness=live`；命令不可用时须显式 `--confirm-worker-finished`。
   3. 分支须已包含 main（否则拒绝，要求先变基），且该分支头存在通过的带票检查证据（自行查明 `tools/check.ps1`／`fast_check.py` 现有的通过记录方式，不改它们；找不到可靠证据就要求传 `--check-log` 并核对其含 `CHECK PASS`）。
   4. `git merge --ff-only`。
   5. `python tools/complexity.py --accept <票号>`，有变化则单独提交。
   6. 把工作树中 `build/` 与 `data/derived/` 下 main 检出里没有的目录复制到 main 检出（只本地、git 忽略）；打印清单。
   7. `git merge-base --is-ancestor` 确认后删分支、`git worktree remove`；工作树删除失败不视为合并失败，打印手工步骤。
   - 不写 `docs/decisions.md`、不推送、不改 CONTINUE／progress（主控做）。
   - 现有快检缓存按阶段存输入指纹。用 `--check-log` 提供本票全量通过日志，运行前在日志首行记录 `CHECK HEAD <完整提交 SHA>`，保留检查输出与退出码。重试时以新核对的 main 头传 `--expect-main`。
2. `tools/cpu_lock.py` 追加持锁记录：每次释放时向 git 公共目录下 `cpu_lock_holds.jsonl` 追加一行（开始、结束、秒数、命令前 200 字符、cwd）。持锁超过 1,200 秒时在 stderr 打印警告。新增 `--report [--days N]` 列出超时记录。只追加，不改排队语义。
3. `tools/ticket_lint.py --ticket <票号>`：读 `ops/tasks/<票号>.json` 的 `brief`（票书路径）。
   - 票书「依据」节的每个列表项须含锚点（`路径:行` 或 `路径:行-行`，且路径在开票基线存在）或"原生打印"加产物路径；否则报错并列出该行。
   - 票 JSON `"behavior": true` 时，票书须含「结构变化」与「门的盲区」两节，且非空。
   - 只检查传入的票；不追溯旧票。
4. 测试 `tests/mrg/verify.py`：用临时 git 仓与伪造的 worker-list 输出覆盖：main 移动被拒、存活工人被拒、未含 main 被拒、复杂度接受、产物复制、is-ancestor 前不删分支、重入；锁记录追加与超时警告（用假时钟或短阈值参数）；ticket_lint 正反例各 ≥3。退出 0，最后一行 JSON 含 `gates`。

## 结构变化／门的盲区
本票非行为票，不适用。

## 验收（预登记）
- `python tests/mrg/verify.py` 退出 0。
- 带票 `-Fast` 检查与全量检查退出 0；黄金日志与 C1 不变（不改产品代码）。
- 主控用 `merge_ticket.py` 合并本票自身作为实测。
- 新增工具行数报复杂度额度。

## 范围
允许：`tools/merge_ticket.py`、`tools/ticket_lint.py`、`tools/cpu_lock.py`、`tests/mrg`、`docs/TICKET_MRG.md`、`docs/REPORTS/mrg-tools.md`、`ops/tasks/mrg-tools.json`。
人谱原谱、昵称、文件名不得进入日志、回执或对话。

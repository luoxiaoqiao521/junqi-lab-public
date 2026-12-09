# 票 ENT `ent-forward-state`：只留前向上下文（第 1 段）

来源：主控经 Gemini 商议后裁定（decisions 2026-12-09「低熵运行」条）。目标：工人开工只读 AGENTS.md、本票与票 JSON（加按路径匹配的约束）；主控恢复只读 AGENTS.md、`ops/CONTINUE.md`、约束表。历史留档但不进入任务上下文。文件名不改（工具依赖现名），内容改为生成。

## 依据（主控核对；不符即停）
- `tools/state.py:118` 读 `ops/progress.json`，`tools/state.py:124` 用其 `current`、`status`、`receipt` 字段。
- `tools/confirm_opening.py:88` 写 `ops/CONTINUE.md`，`tools/confirm_opening.py:92` 写 `junqi-next` 标记，`tools/confirm_opening.py:93` 写 `ops/progress.json`。
- `tools/check_scope.py:11` 起的保护文件含 `docs/decisions.md`、`ops/continue.md`：工人不改这两个文件，只交生成工具，主控运行并提交。
- `tools/merge_ticket.py:151` 的 `cleanup` 为第 7 步，归档作为其后的第 8 步。
- 大量工具与测试按 `docs/REPORTS/`、`ops/tasks/` 路径引用旧产物（如 `tools/complexity.py:10` 一带的 `ops/` 路径，及 `tools/` 下数十个脚本），故搬迁前必须做引用扫描。

## 做什么
1. **第 0 步引用扫描**：列出 `tools/`、`tests/`、`config/`、`web/`、`*.ps1` 中按路径引用 `docs/TICKET_*`、`docs/REPORTS/*`、`ops/tasks/*`、`docs/*.md` 的全部位置，输出 `build/ent/references.json`。被现役代码引用的文件不搬；只搬无引用的已关闭票书、票 JSON 与回执。另把 `docs/AGENT_ROLES.md`、`docs/OPEN_QUESTIONS.md`（内容已与现状相反）在无现役引用时搬入 `archive/docs/`。把清单与计数写入回执后再动手。
2. `tools/forward_state.py`：从 `ops/tasks/*.json`（未关闭的票）、`ops/forward.json`（主控手写的当前里程碑、下 1–3 步、现行授权，≤25 行）和 git（main 头）生成 `ops/CONTINUE.md`（保留 `junqi-next` 标记格式）与 `ops/progress.json`（保留 `current`、`status`、`receipt`、`next` 字段）。`--write` 写文件，`--check` 只比较生成结果与现文件，不一致退出 1。生成的 CONTINUE ≤60 行，不含已合并票的叙述。
3. `tools/close_ticket.py <票号> [--retire]`：把票书、票 JSON、回执 `git mv` 到 `archive/tickets/`、`archive/tasks/`、`archive/reports/`，向 `archive/ledger.jsonl` 追加一行（票号、提交、门槛结论、豁免、原路径→新路径）；被引用扫描命中的文件拒绝搬并列出。`--retire` 用于未合并即停的票（分支保留）。`tools/merge_ticket.py` 增第 8 步调用它（失败只警告，不回滚合并）。
4. `tools/context_caps.py`：检查 AGENTS.md ≤30 行、生成的 CONTINUE ≤60 行、`ops/constraints.json` 每条须有 `paths`、`rule`、`why`、`reopen`、`anchor`（锚点路径须存在）、活动票书 ≤85 行、`ops/tasks/` 中没有已合并的票。单独可运行，退出码表示结果；接入 `agent_lint`／`check.ps1` 留第 2 段（CA 合并后）。
5. `tools/ticket_lint.py` 增：票 JSON `allowed` 路径命中 `ops/constraints.json` 的 `paths` 前缀时，票书须引用该约束编号。
6. 测试 `tests/ent/verify.py`：临时 git 仓覆盖生成与 `--check`、搬迁拒绝被引用文件、台账追加、上限超出、约束锚点缺失、约束未引用；最后一行 JSON 含 `gates`。

## 结构变化／门的盲区
非行为票，不适用。

## 验收（预登记）
- `python tests/ent/verify.py` 退出 0；带票 `-Fast` 与全量检查退出 0，黄金日志与 C1 不变。
- 引用扫描清单与实际搬迁清单一致；搬迁后全量检查仍通过（证明未断引用）。
- 主控用 `forward_state.py --write` 生成 CONTINUE／progress 并提交，`--check` 通过。

## 范围
允许：`tools/forward_state.py`、`tools/close_ticket.py`、`tools/context_caps.py`、`tools/ticket_lint.py`、`tools/merge_ticket.py`、`tests/ent`、`archive`、`docs`（只限搬迁已关闭且无引用的票书、回执与上述两份过时文档，以及本票票书与回执）、`ops/tasks`（只限搬迁已关闭且无引用者及本票 JSON）。
不改：`tools/agent_lint.py`、`tools/check.ps1`、`tools/fast_check.py`、`tools/run_job.py`（CA 在改）、`docs/decisions.md`、`ops/CONTINUE.md`（受保护，主控提交）。
人谱原谱、昵称、文件名不得进入日志、回执或对话。

## 主控修订

问题卡成立，主控失误：票书两条要求互相矛盾。裁定：
1. "ops/tasks 中没有已合并票"改为"没有**无现役引用**的已合并票"。被现役代码固定引用的历史票 JSON、回执原地保留（它们是测试夹具，如 tests/fast/verify.py:12、tests/verify/ops1.py:101、tools/publish_export.py:24、tests/pub/verify.py:19），豁免清单不得手写，由 context_caps 每次运行引用扫描自动得出，于是调用方一旦删除就会自动要求归档。不迁移调用方（范围外，且有 CA 冲突）。
2. 其余 34 个有固定引用的归档范围文件同理原地保留；无引用的照搬。
3. 主控输入已在 main 6417751：ops/forward.json、ops/constraints.json（11 条，锚点指向 archive/ 下旧入口文件的逐字快照或 decisions.md），以及 archive/continue-20261209.md 等快照。请变基到 6417751，把票 JSON 的 baseline 改为 6417751，用这两份输入跑生成与约束校验。
4. 票书本条修订原样追加到 docs/TICKET_ENT.md 末尾"主控修订"节。
人谱原谱、昵称、文件名不得进入日志、回执或对话。

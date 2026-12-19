# 票 PUB4 `publish-update-4`：把当前源码更新到用户的 GitHub（规则同 PUB2、PUB3）（票书格式 2）

用户 2026-12-15 要求把当前内容上传到 GitHub 以防关键资料丢失，确认"放在惯常的仓库位置并更新内容"，由 Codex 工人执行。即按 `docs/PUBLISHING.md`：只推导出仓库的快照，不含真人数据、不含书籍、不含私有 v3 移植（`private/`），人谱文件名换占位名；在两仓现有快照上追加一个新快照提交，**不改写历史、不强推**。

## 依据

- 上传规则「## 一律不得上传 / Never upload」：`docs/PUBLISHING.md:6`；书籍排除清单「## 书籍排除清单 / Book exclusions」：`docs/PUBLISHING.md:17`。
- 推送由用户明确决定「4. 工具从不添加远端、从不推送。是否推送 GitHub 由用户明确决定；仓库建议设为 private。」：`docs/PUBLISHING.md:54`。
- 导出工具拒绝带远端的导出仓「raise SystemExit('EXPORT ERROR: publish repo has a remote; pushing is a separate, explicit user decision')」：`tools/publish_export.py:89`。
- 导出参数「parser.add_argument('--out', type=Path, default=Path('D:/junqi-lab-publish'))」：`tools/publish_export.py:60`。
- 上次发布后的两仓状态（`main` 均为 `757f4d99…`）「PUB3（归档 `26774b8`）」：`docs/decisions.md:1100`。
- 上次流程「- 流程同 PUB2：暂存仓导出 → 克隆两仓 → 推送前全历史扫描 → 以占位作者追加快照提交（父提交为远端现 `main`）→ 推送后全历史复扫。」：`archive/tickets/TICKET_PUB3.md:20`。

## 待测

- 两仓远端 `main` 是否仍为 `757f4d99…`（之后若有其他会话推送则不同）：第 1 步 `git ls-remote` 核对，不同即停报。

## 设计选择

- 流程同 PUB2：暂存仓导出 → 克隆两仓 → 推送前全历史扫描 → 以占位作者追加快照提交（父提交为远端现 `main`）→ 推送后全历史复扫。
- 导出源为开工时的 main HEAD（不含工作树未跟踪文件）。

## 步骤（每步失败即停报，不要绕过）
1. 在本工作树（HEAD＝main）导出到无远端的暂存仓：`python tools/publish_export.py --out D:/junqi-lab-publish-staging --archives D:/junqi-lab`，须 `PUBLISH CHECK PASS`；核对 10 个书籍路径、`private/` 下任何路径、以及 `archive/` 中含 `tutorial`、`book-`、`book_`、`BOOK_` 的路径均不在导出中。
2. 两个远端（`junqi-lab-public`、`junqi-lab`，地址见 `docs/decisions.md:556` 一带）各做一次：克隆到 `D:/junqi-lab-public-clone`、`D:/junqi-lab-clone`（已存在则 `git fetch` 并重置到 `origin/main`）。`git ls-remote origin` 只允许 `HEAD` 与 `refs/heads/main`，且 `main` 须为 `757f4d99…`；否则停，只报引用名与提交。
3. 对现有远端历史跑 `python tools/publish_check.py --repo <克隆>`，须 PASS。
4. 用暂存仓文件替换克隆工作区（保留 `.git`），以占位作者 `junqi-lab <noreply@example.invalid>` 提交 `Snapshot of source <main 短哈希>`（父提交为 `757f4d99…`）；再跑全历史 `publish_check` 须 PASS。
5. `git push origin main`（**不加 --force**；被拒即停报）。认证失败即停报，凭据不得进入文件、日志或回执。
6. `git ls-remote origin` 确认 `main` 指向新提交；推送后全历史复扫须 PASS。

## 验收（预登记）
- 两仓推送后 `main` 均指向各自已扫描的新提交，父提交为 `757f4d99…`；推送前、推送后全历史扫描均 PASS；书籍路径与 `private/` 路径均为 0。
- 回执只出计数与路径：新提交哈希、文件数、占位名数量、扫描结果；不出被替换的名字。回执的"原因"行写各门槛通过或失败的原因。

## 范围
仓库内只允许：`docs/TICKET_PUB4.md`、`docs/REPORTS/publish-update-4.md`、`ops/tasks/publish-update-4.json`。外部写入只限上述暂存仓、两个克隆与推送。
人谱原谱、昵称、文件名不得进入日志、回执或对话。

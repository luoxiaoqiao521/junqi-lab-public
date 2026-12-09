# 票 PUB2 `publish-update-2`：把当前源码更新到用户的 GitHub（规则同 PUB）

用户 2026-12-09 要求："让 Codex 把项目源码更新到 GitHub，上传要求和之前一样"。即：不含真人数据、不含书籍、人谱文件名换占位名，按 `docs/PUBLISHING.md`。本次是在已有干净快照上追加一个新快照提交，**不改写历史、不强推**。

## 依据（主控核对；不符即停）
- 上传规则与书籍排除清单：`docs/PUBLISHING.md:6`（一律不得上传）、`docs/PUBLISHING.md:17`（书籍排除清单）。
- 导出工具拒绝带远端的导出仓、推送须另行明确：`tools/publish_export.py:87`、`tools/publish_export.py:88`。
- 上次发布流程与两仓现状：`archive/tickets/TICKET_PUB.md:11`（步骤）；`docs/decisions.md:559`（两仓 `junqi-lab-public`、`junqi-lab` 均为唯一提交 `e2cedc32…`）。
- 书籍排除清单在导出工具中硬编码，故 ENT 归档时这 10 个路径因被引用而原位保留：`tools/publish_export.py:24`；主控已用 `git ls-files` 核对 10 个路径均在原位。

## 步骤（每步失败即停报，不要绕过）
1. 在本工作树（HEAD＝main）导出到无远端的暂存仓：`python tools/publish_export.py --out D:/junqi-lab-publish-staging --archives D:/junqi-lab`，须 `PUBLISH CHECK PASS`；核对 10 个书籍路径与 `archive/` 中任何含 `tutorial`、`book-`、`book_`、`BOOK_` 的路径均不在导出中。
2. 对两个远端各做一次：克隆到 `D:/junqi-lab-public-clone`、`D:/junqi-lab-clone`（已存在则 `git fetch` 并重置到 `origin/main`）。`git ls-remote origin` 只允许 `HEAD` 与 `refs/heads/main`，且 `main` 须为 `e2cedc32…`（以 `docs/decisions.md:559` 为准）；否则停，只报引用名与提交。
3. 先对现有远端历史跑 `python tools/publish_check.py --repo <克隆>`，须 PASS。
4. 用暂存仓文件替换克隆工作区（保留 `.git`），以占位作者 `junqi-lab <noreply@example.invalid>` 提交 `Snapshot of source <main 短哈希>`（父提交为 `e2cedc32…`）；再跑全历史 `publish_check` 须 PASS。
5. `git push origin main`（**不加 --force**；被拒即停报）。认证失败即停报，凭据不得进入文件、日志或回执。
6. `git ls-remote origin` 确认 `main` 指向新提交。

## 结构变化／门的盲区
非行为票，不适用。

## 验收（预登记）
- 两仓推送后 `main` 均指向各自已扫描的新提交，父提交为 `e2cedc32…`；两次扫描（推送前、推送后全历史）均 PASS；10 个书籍路径均不存在。
- 回执只出计数与路径：新提交哈希、文件数、占位名数量、扫描结果；不出被替换的名字。

## 范围
仓库内只允许：`docs/TICKET_PUB2.md`、`docs/REPORTS/publish-update-2.md`、`ops/tasks/publish-update-2.json`。外部写入只限上述暂存仓、两个克隆与推送。
人谱原谱、昵称、文件名不得进入日志、回执或对话。

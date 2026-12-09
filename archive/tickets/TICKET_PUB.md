# 票 PUB `publish-update`：把项目更新到用户的 GitHub（不含真人数据与书籍）

用户 2026-12-09 明确要求推送到其 GitHub：`https://github.com/luoxiaoqiao521/junqi-lab-public`（现 HEAD `d48ad0b`，公开可读）。
规则：`docs/PUBLISHING.md`；红线 8；名字已同意用占位名（`NAME-001`…）。

## 1. 排除清单（主控已核对）
- **书籍内容**：`docs/REPORTS/book-identity-priors.md`、`docs/REPORTS/book-to-junqi-training.md`、`docs/REPORTS/tutorial-rules-and-tests.md`、`docs/REPORTS/tutorial-techniques.md`、`docs/REPORTS/tutorial-techniques.status.json`、`ops/BOOK_TACTICS_QUEUE.md`、`ops/tasks/ts-tutorial-techniques.json`、`tools/tutorial_extract.py`、`tools/tutorial_ocr.ps1`、`tools/tutorial_raster.py`。
- **真人数据**：`data/`、`build/`、`dist/`、人谱目录等由导出工具原有禁止路径挡住；文本里的人谱文件名自动换占位名。
- `tests/book_piece_priors.cpp`、`tests/deadline_book_*.h` 是算法代码（"book"指开局库／战术），不含书籍或人谱内容，保留。

## 2. 步骤（每步失败即停报，不要绕过）
1. 给 `tools/publish_export.py` 增加显式排除清单（上面 10 个路径；导出时删除，并断言导出仓不含任何路径名或文件名含 `tutorial`／`book-`／`BOOK_` 的书籍文件之外的例外须逐条列明），并在 `docs/PUBLISHING.md` 双语注明。单测：排除项不在导出中。`tools/check.ps1 -Ticket publish-update -Fast` 通过后提交。
2. 在**本工作树**（分支 HEAD＝main＋本票改动）运行导出到**无远端**的暂存仓：`python tools/publish_export.py --out D:/junqi-lab-publish-staging --archives D:/junqi-lab`；必须 `PUBLISH CHECK PASS`。之后把本工作树 `data/private/placeholder_map.json` 复制到 `D:/junqi-lab/data/private/`（保持日后导出的占位名稳定）。
3. 克隆公开仓到 `D:/junqi-lab-public-clone`；**先对现有公开历史**跑 `python tools/publish_check.py --repo D:/junqi-lab-public-clone`。若 FAIL（历史已有泄漏）：**停**，只报路径与计数，等用户决定是否改写公开历史。
4. 用暂存仓文件替换克隆仓工作区（保留 `.git`），以占位作者 `junqi-lab <noreply@example.invalid>` 提交 "Snapshot of source <main 短哈希>"；再跑 `publish_check.py --repo D:/junqi-lab-public-clone`（全历史）必须 PASS，并核对排除清单路径均不存在。
5. `git push origin main`。认证失败即停报（由用户登录），不得把凭据写入任何文件或日志。
6. 回执：推送后的提交哈希、文件数、占位名数量、排除清单、两次扫描结果；只出计数与路径，不出被替换的名字。

## 范围
仓库内允许：`tools/publish_export.py`、`tests/pub`、`docs/PUBLISHING.md`、`docs/REPORTS/publish-update.md`、`docs/TICKET_PUB.md`、`ops/tasks/publish-update.json`。外部写入只限步骤 2–5 的暂存仓、克隆仓与推送。

## 主控修订：替换公开仓历史

用户在收到已有公开历史的扫描结果后，授权把已通过扫描的干净快照作为公开仓唯一提交强推到 `main`。以下步骤接续停在第 3 步的发布流程。

1. 在公开仓克隆中用 `git ls-remote origin` 列出全部远端引用。若发现 `HEAD` 和 `refs/heads/main` 以外的引用，立即停止，只报告额外引用名及其指向的提交，等用户决定。
2. 若远端仅有 `main` 和 `HEAD`，在克隆仓用 `git checkout --orphan` 建新分支，换入暂存快照。以 `junqi-lab <noreply@example.invalid>` 提交 `Snapshot of source <main 短哈希>`，核对它为唯一提交且无父提交。
3. 用 `python tools/publish_check.py --repo D:/junqi-lab-public-clone <新分支名>` 单独扫描该提交，必须 `PUBLISH CHECK PASS`，并核对 10 个排除路径均不存在。
4. 用 `git push --force origin <新分支名>:main` 发布，认证失败即停报。凭据不得进入文件、日志或回执。
5. 用 `git ls-remote origin` 确认 `main` 指向已扫描的新提交。回执记录新提交哈希、文件数、占位名数、两次扫描结果，并注明 GitHub 可能仍按旧哈希短期提供 `d48ad0b`，已有克隆／分叉保留旧历史。

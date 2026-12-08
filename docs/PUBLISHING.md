# 上传到 GitHub 前 / Before pushing to GitHub

依据红线 3、4、8。推送会上传**全部历史**，不只是当前文件。
Based on red lines 3, 4 and 8. A push uploads the **whole history**, not just the current files.

## 一律不得上传 / Never upload

| 类别 Category | 具体 What exactly |
| --- | --- |
| 人谱与棋谱档案 Human game records | `QIPAN/`、`junq/`、`Layout library/`、`新建文件夹/`；任何 `.jgs .jqr .jqg .jqh`；`data/raw/`。<br>The archive folders above; any `.jgs .jqr .jqg .jqh` file; `data/raw/`. |
| 人谱衍生数据 Data derived from human games | `data/derived/` 全部，即使已脱敏（如 C3 布局先验、913 局教师集）。<br>All of `data/derived/`, even de-identified (e.g. the C3 layout prior, the 913-game teacher set). |
| 个人标识 Personal identifiers | 昵称、账号、人谱文件名（常含昵称），出现在任何文件、回执、日志、提交说明中都不行。<br>Nicknames, accounts, and archive file names (they often contain nicknames), anywhere: files, receipts, logs, commit messages. |
| 第三方内容 Third-party content | `third_party/`、勇芳军棋迷的数据、教程电子书原文（`四国军棋电子书教程/`、`四暗系统教程/`，版权）。<br>`third_party/`, 勇芳 data, the tutorial e-books' text (copyright). |
| 构建与私有产物 Build and private artifacts | `build/`（含对局轨迹、冻结 v3 `build/private/`）、`dist/`。<br>`build/` (game traces, the frozen v3 in `build/private/`), `dist/`. |
| 本机配置与凭据 Local config and credentials | `ops/claude-login.ps1`、`.env`、`*.local.json`、任何令牌或密码。<br>Login scripts, `.env`, `*.local.json`, any token or password. |

## 书籍排除清单 / Book exclusions

导出时排除以下书籍内容及处理工具。其他路径中出现 `tutorial`、`book-` 或 `book_` 时，导出会停止等待核对，匹配不区分大小写。

The export excludes the following book materials and processing tools. Any other path matching `tutorial`, `book-`, or `book_` (case-insensitive) stops the export for review.

- `docs/REPORTS/book-identity-priors.md`
- `docs/REPORTS/book-to-junqi-training.md`
- `docs/REPORTS/tutorial-rules-and-tests.md`
- `docs/REPORTS/tutorial-techniques.md`
- `docs/REPORTS/tutorial-techniques.status.json`
- `ops/BOOK_TACTICS_QUEUE.md`
- `ops/tasks/ts-tutorial-techniques.json`
- `tools/tutorial_extract.py`
- `tools/tutorial_ocr.ps1`
- `tools/tutorial_raster.py`

以下开局库及战术测试代码保留。The following opening-book and tactics test code is retained.

- `tests/book_piece_priors.cpp`
- `tests/deadline_book_cover.h`
- `tests/deadline_book_slot.h`

## 可以上传 / May upload
代码（`core/ observe/ belief/ strategy/ sim/ tests/ tools/ web/`）、规则与配置、文档；只含聚合数字的回执；本引擎自对弈产生的日志与冻结夹具。
Code, rules and config, docs; receipts with aggregate numbers only; logs and frozen fixtures from our own engine's self-play.

## 发布方式：只推导出仓库 / How to publish: push only the export repo
本仓历史从不改写、从不推送（回执、票、状态门禁都记录提交哈希）。发布用**导出仓库**：
This repo's history is never rewritten or pushed (receipts, tickets and the state gate record commit hashes). Publishing uses an **export repo**:

1. 把你自己的昵称、账号逐行写入 `data/private/publish_denylist.txt`（不入库）；人谱文件名由工具自动加入。
   Add your own nicknames and accounts, one per line, to `data/private/publish_denylist.txt` (never committed); archive file names are added automatically.
2. 在主检出运行 `python tools/publish_export.py`。它把当前已跟踪文件导出为 `D:/junqi-lab-publish` 中的一个快照提交（占位作者 `junqi-lab <noreply@example.invalid>`），把人谱名替换为固定占位名 `NAME-001`…（对照表只留在本仓 `data/private/`），并要求导出仓 `publish_check` 通过。
   Run `python tools/publish_export.py` in the main checkout. It writes tracked HEAD as one snapshot commit into `D:/junqi-lab-publish` (placeholder author), replaces archive names with stable placeholders `NAME-001`… (the mapping stays only in this repo's `data/private/`), and requires `publish_check` to pass on the export repo.
3. 匹配规则：英文名按整词（以 ASCII 字母数字为边界，紧贴中文也算），中文按子串。
   Match rule: English names as whole words (ASCII boundaries, so a name written against Chinese text still counts); Chinese as substrings.
4. 工具从不添加远端、从不推送。是否推送 GitHub 由用户明确决定；仓库建议设为 private。
   The tools never add a remote or push. Pushing to GitHub is the user's explicit decision; keep the repository private.

## 本仓自查（可选）/ Checking this repo (optional)
1. `python tools/publish_check.py --refresh-denylist`，再把你自己的昵称、账号逐行加进 `data/private/publish_denylist.txt`（该文件不入库）。
   Refresh the denylist, then add your own nicknames and accounts, one per line, to `data/private/publish_denylist.txt` (never committed).
2. `python tools/publish_check.py` 必须 `PUBLISH CHECK PASS`。它扫描所有分支与标签的全部历史，只输出路径与计数，不输出命中词。
   It must print `PUBLISH CHECK PASS`. It scans all history of all branches and tags and prints paths and counts only, never the matched terms.
3. 提交邮箱会公开；需要时改用 GitHub 的 noreply 邮箱。仓库建议设为 private。
   Commit e-mails become public; use GitHub's noreply address if needed. Keep the repository private.
4. 若检查失败：历史里已有的内容不能靠删文件解决，须先改写历史再推送（先问主控）。
   If it fails: deleting the file is not enough once it is in history; history must be rewritten before pushing (ask the controller first).

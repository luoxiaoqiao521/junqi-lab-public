# 票 FAST `fast-check`：开发内循环提速（目标 20–100×），全量 check 语义不变

用户 2026-12-09："快 100 倍"。主控判定：v3 面板受 Python v3 仲裁限制，整体 100× 不可信；**开发内循环**可以。现状：每次全量 check 约 300 秒，`tools/build.ps1` 每次以 /O2 重编全部 24 个目标并对每个头文件单独编译探针。

## 第 0 步：测量（必做）
逐段计时全量 check（编译各目标、头文件探针、各测试段），写入回执；找出前三大耗时。

## 做什么
1. 增量构建：按（源文件及其 include 闭包内容哈希＋编译参数＋编译器版本）缓存目标，未变则跳过；头文件探针同样按哈希缓存。缓存放 `build/`，可一键清除。
2. `tools/check.ps1 -Fast`：只构建受改动影响的目标、只跑受影响的测试段（按 include 闭包与目标→测试映射），并始终跑冻结门禁中最便宜的子集与 lint、scope、复杂度。
3. 默认（不带 -Fast）全量 check 的通过条件与输出语义不变；合并前仍须全量 check。

## 验收（预登记）
- 测量表：改动前后全量（冷缓存、热缓存）与 -Fast 在三类典型改动上的耗时（只改 tests、只改一个 sim 头、只改 web）。目标：-Fast 典型改动 ≥20×，热缓存全量 ≥3×。
- **不漏检**：从 git 历史挑 ≥5 个曾被全量 check 抓到的真实失败（如头文件不自包含、lint、范围、黄金日志变化），逐个在工作树重现，-Fast 必须同样失败；任一漏检即停。
- 冷缓存全量 check 与改前逐项相同（黄金日志、审计、包），退出 0。
## 范围
允许：`tools/build.ps1`、`tools/check.ps1`、`tools/fast_check.py`、`tests/fast`、`docs/REPORTS/fast-check.md`、`docs/TICKET_FAST.md`、`ops/tasks/fast-check.json`。
注意：INV 也会在 `tools/check.ps1` 加一行运行 inv；两票先后合并时由主控解决冲突。

## 主控修订（2026-12-09，改后测量前预登记）

1. 先消除固定开销。每次 check 只初始化一次 vcvars 环境，四个 core 源只编译一次并复用对象。目标和独立头探针分别用一次 `cl /MP` 批量编译，保留 `/W4 /WX` 等参数。冷缓存全量保持原检查语义、黄金日志与 C1 审计字节及发布包项目，报告耗时。
2. 再在 `build/` 内按内容哈希缓存目标和头探针。默认全量仍运行全部检查段。
3. `-Fast` 只执行受影响段，hypothesis 预检由传递依赖触发。lint、范围、复杂度及最便宜的冻结子集每次执行。
4. 速度以第 0 步全量基线 328.937 秒为分母。只改 tests（`tests/c2_evidence_tests.cpp`）及只改 Web（`web/app.js`）各要求至少 20×。只改广泛包含的头（`sim/decision.h`）要求至少 5×。热缓存全量要求至少 3×，冷缓存全量只报告实测（预计 5–8×）。计时从同一热基线分别加入非语义变更。历史失败复现仍要求至少五个，任一漏检停票。

开发时用 `pwsh -NoProfile -File tools/check.ps1 -Ticket <票号> -Fast`。首次运行会补齐缺失的构建产物和检查段。清除本工作树的 `build/fast-check/` 即可从冷缓存开始。验收用 `python tools/cpu_lock.py -- python tests/fast/verify.py benchmark` 和同一入口的 `historical` 模式，执行期间该工作树须串行使用。

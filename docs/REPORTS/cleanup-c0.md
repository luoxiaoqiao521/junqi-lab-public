# 清理 C0 第一片：移出前向路径不可达的 tools 脚本

主控亲自执行（用户 2026-12-07 授权），独立工作树 `Toothless/cleanup-c0`，删除前标签 `archive/pre-cleanup-c0` 保留全部历史。

## 做了什么
- 以现役入口为根（`tools/check.ps1`、`tools/build.ps1`、`Start-MVP.cmd`、`start-mvp.ps1`、`core/ observe/ belief/ strategy/ sim/ tests/ web/ public_sdk/` 全部、`ops/` 下非散文文件、AGENTS 与现役计划文档），按文件名令牌做引用闭包。
- tools/ 403 个脚本中可达 112；不可达 291。本片只删其中**无任何引用、或只被回执／散文计划提及**的 157 个（15,596 行，含 `serial_*` 79 个）。
- 保留清单：`tools/confirm_opening.py`（既有约定的 `junqi-next` 写入器，虽无现役调用，改动须用户裁定）。
- 推迟到第二片：134 个只被其他不可达代码引用的脚本（18,083 行），需逐簇确认。
- 动态拼名检查：现役代码中两处 f-string 拼名均指向 build/ 产物，不指向 tools/。

## 验收
| 项 | 结果 |
| --- | --- |
| 余下 Python 静态导入 | 通过；仅 `tools/tutorial_extract.py`、`tools/tutorial_raster.py` 缺可选依赖 `olefile`，与本片无关（删前即如此） |
| 全量 check 至范围步前全部步骤 | 通过：黄金日志 `cb9ae7c4…07bc7d`，C1 四策略审计 `f45e039f…` 逐字节一致，web 逻辑、依赖与包含闭包、行数预算、负面夹具、串行回执夹具 |
| 全量 check 末步（范围） | 首跑因未指定票失败；补 `ops/tasks/cleanup-c0.json` 后通过 |
| 冻结门禁 11/11 | 由 check 覆盖的部分通过；C2／P0-3b 夹具在 build 阶段通过 |

## 未确认与已知差异
- 回执中指向已删脚本的链接成为悬空链接，按标签可复原；回执索引未改。
- 引用闭包按文件名令牌，可能把仅在散文中被提及、但人工手动运行的脚本判为可删；如有需要从标签恢复。
- 耗时：全量 check 单次（含构建）约数分钟，精确值未记（末步失败未打印总时）；吞吐、峰值内存未测。

## 第二片（分支已提交，待全量 check 后合并）
- 删除第一片推迟的 134 个脚本（18,083 行，37 个连通簇，最大簇 69 个）。复核：无一被现役代码引用；21 个被 `docs/review_inputs/t0-seed-inventory.json` 以字符串记录，
  该文件是 T0 一次性审计产物，其测试扫描 git 历史对象而非工作树，且不在 check 中。
- CONTINUE 所列已验证资产的现役实现（`wave9_core`、`wave5_tables`、`b0_scorecard`、`tests/m1_*`）均保留；删除的是 Wave 7 驱动与结果脚本。
- 静态导入无新增缺失；现役脚本中的脚本路径引用无悬空（5 个指向 build/ 私有棋手，从未入库）。
- 两片合计：tools/ 由 403 个脚本减至 132 个文件，tools Python 由 49,425 行减至 15,939 行。
- 全量 check 待 K1 时延测量结束后再跑，避免抢 CPU。

## 合并前终验
- 加入复杂度棘轮与 Ponytail 定制规则（`docs/COMPLEXITY_RULES.md`、`tools/complexity.py`、`ops/complexity.json`）后，`pwsh tools/check.ps1 -Ticket cleanup-c0` 整条退出 0，`CHECK PASS elapsed_seconds=265.5`；棘轮 product_lines=9939、tools_files=113、tools_lines=16280、policy_names=11、policy_flags=8、无升级条件捷径 0。
- 中途一次范围失败：把 main（含主控保护文件）并入本分支后，范围基线未随之前移；已把基线设为并入的 main 顶端 c37e989。
- K1 在棘轮引入前已过门，按声明增长 +268 产品行记入基线。峰值内存未测。

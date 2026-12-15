结论 通过。`codex/publish-update-3` 的发布六步、范围检查、回执 lint 和 Fast 验收均通过。
原因 暂存树排除了书籍及私有材料。两仓原引用等于票书基线，候选树等于暂存树，两次推送后的引用都等于已扫描的候选提交。所有扫描的禁止路径和词表命中均为 0。
做了什么 从 `f5a0430af442c10731987cef2bbb75cd5bc1a94a` 导出快照，分别向两仓的 `main` 追加 1 个提交。本地票据删除 0 项。
门槛 1 通过。暂存提交 `5efd0938bab5913cc58fc9ea848153a397c1181f`，全历史扫描 PASS，扫描对象 1,631 个。10 项书籍路径、归档书籍模式和 `private/`、`data/`、`build/`、`third_party/` 路径均为 0。
门槛 2–3 通过。两仓原有引用仅为 `HEAD` 和 `refs/heads/main`，均为 `741fba279e84d43ad293d393c6e043610dfa977f`。旧历史扫描各 PASS，扫描对象各 1,256 个。
门槛 4 通过。两仓的候选提交均为 `757f4d9925cfc821a1d4c4a8b8d26338d3464a96`，直接继承登记基线，文件树均为 `0fcca0e537065d2c4042ece381cce412db9ef664`。候选历史扫描各 PASS，扫描对象各 1,624 个。
门槛 5–6 通过。`junqi-lab-public` 与 `junqi-lab` 普通推送均退出 0。两仓的 `HEAD` 和 `refs/heads/main` 均为 `757f4d9925cfc821a1d4c4a8b8d26338d3464a96`，推送后全历史复扫各 PASS，扫描对象各 1,624 个。
门槛 本地通过。范围检查确认 1 个票据路径，回执与日志 lint 均通过。票据 Fast 退出 0，执行 13 个检查阶段，耗时 142.268 秒。
产物 `docs/REPORTS/publish-update-3.md`、`D:/junqi-lab-publish-staging`、`D:/junqi-lab-public-clone`、`D:/junqi-lab-clone`。Fast 完整输出 `build/fast-check/publish-update-3.log`。
未确认 无发布未验项。
关键数 暂存与两仓快照各 1,463 个文件，两仓历史各 3 个提交。词表 13,106 项，替换 11 个文件中的 24 处，本机映射 19 个占位名。吞吐和峰值内存未测。
待决问题 无。

结论 本票发布门槛通过。`codex/publish-update-2` 对应的两个 GitHub 仓库已更新。
做了什么 按主控裁定将票据基线改为 `d4eac65`（提交 `069a50a`），用主检出的词表与占位映射从修订后的源码 `b7fa7dac31217cccd26519511d80500a4f41cf7a` 导出，并普通推送到两个仓库。源码工作树无文件删除，导出排除 10 项书籍路径。
门槛 0 通过。主检出 HEAD 符合修订值，暂存仓无远端。范围检查完整输出为 `PASS task scope publish-update-2; changed paths=2`。
门槛 1 通过。暂存提交 `643a9466df54d3b03928d61dc330fa623978798c` 全历史扫描 PASS，排除清单和归档书籍路径命中均为 0。
门槛 2–3 通过。更新前两仓远端仅有 `HEAD` 和 `refs/heads/main`，均指向唯一提交 `e2cedc323574d736990db9bf5bff08f86682a5a8`。旧历史扫描均 PASS。
门槛 4 通过。两个候选提交均为 `741fba279e84d43ad293d393c6e043610dfa977f`，直接继承登记父提交，文件树与最终暂存快照一致。候选全历史扫描均 PASS。
门槛 5–6 通过。`junqi-lab-public` 与 `junqi-lab` 的 `HEAD` 和 `refs/heads/main` 均指向上述候选提交。推送后的两仓全历史复扫均 PASS。
产物 `docs/REPORTS/publish-update-2.md`、`D:/junqi-lab-publish-staging`、`D:/junqi-lab-public-clone`、`D:/junqi-lab-clone`。范围检查输出与发布检查结果见上。
未确认 应用构建与运行验收未执行，本票验证范围为源码发布。
关键数 两仓各 2 个提交、1,190 个文件。词表 13,107 项，替换 10 个文件中的 23 处，本机映射 18 项。发布后各扫描 1,256 个对象，禁止路径和词表命中均为 0。耗时、吞吐、峰值内存未测。
待决问题 无。

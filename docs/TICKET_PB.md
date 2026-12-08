# 票 PB `practice-board`：练习台跑我们实际在改进的棋手，并重建

## 依据（主控已核对；不符即停）
- `start-mvp.ps1` 的 `-Policy` 只允许 random／heuristic 系／`flag-route`，默认 `flag-route`（对 v3 约 22%）；T1 `flag-route-belief`（约 37%，需 C3 先验）与 J2 `flag-route-search` 不可选。
- `web/app.js` 第 38 行决策记录白名单与第 232 行棋手名表不含它们，显示"未知棋手"。
- `dist/junqi-mvp/junqi.exe` 与 `build/junqi.exe` 为 12-07 构建，早于 W1（12-08 合并）。

## 做什么
1. `start-mvp.ps1`：允许 `flag-route-belief` 与 `flag-route-search`；**默认改为 `flag-route-belief`**。先验文件取本机 `data/derived/c3-human-layout-prior/`；缺失时**拒绝启动并说明**（不得静默退回其他棋手）。先验只在本机使用，不进 `dist` 包（包白名单不变）。
2. `web/app.js`：棋手名表与白名单接受这两个名字；显示真实棋手名。决策记录现状下 T1／J2 都记为 `flag-route-evidence`——本票只在棋手标题处显示真实名，并在决策面板注明"分项为评分分解，可能不是本着的决定原因"；如实的"由谁决定"字段留给 BL-2（不改 `sim/decision.h`）。
3. 重建 `build/junqi.exe` 与 `dist` 包（`tools/build.ps1`、`tools/package.ps1`），确认含 W1。
4. 用练习台默认入口跑一局全明（`-Mode four-full`）与一局四暗，截取日志验证：棋手名正确、可回放、无"未知棋手"。

## 验收
- 现有回放逐局可读（旧日志兼容）；web 逻辑测试（`tests/web_logic.cjs`）通过；包白名单与预算通过；全量 check 带票退出 0。
- 回执写明默认棋手改变及其理由。

## 范围
允许：`start-mvp.ps1`、`Start-MVP.cmd`、`web/app.js`、`web/index.html`、`tests/web_logic.cjs`、`docs/REPORTS/pb-practice-board.md`、`docs/TICKET_PB.md`、`ops/tasks/pb-practice-board.json`。

## 主控修订
- 第 0 步确认 J2 原生启动需要显式 `JUNQI_SEARCH_CONFIG`。J2 属未晋升基础设施，本票仅新增并默认 T1 `flag-route-belief`，沿用本机 C3 先验与缺失拒绝约定。网页决策记录白名单和棋手名表仅新增 `flag-route-belief`。
- J2 练习台入口及冻结搜索配置待 J2 晋升后一起接入。决策面板评分说明、含 W1 的重建、全明和四暗默认入口验收沿用原票。

# 票 PD `pd-practice-proof`：练习台缺省棋手改为 v3-native-proof（票书格式 2）

课程阶段：练习台（陪练对手），不属课程阶段的训练工作；四暗。用户 2026-12-11 批准：DP 的证明钩子经独立确认明确为正（局均 +3.53 个百分点，95% +0.63～+7.68），练习台缺省棋手从 `v3-native` 改为 `v3-native-proof`，`v3-native` 保留为可显式选择。本票只改缺省与相应的显示、检查与说明。

## 依据

- 练习启动器的缺省选择「$Policy=if($native){'v3-native'}elseif($hasPrior){'flag-route-belief'}else{'flag-route'}」：`start-mvp.ps1:28`；能力查询「& $exe has-policy v3-native | Out-Null」：`start-mvp.ps1:24`；练习模式判定「$practice=$Policy -in @('v3-native','flag-route','flag-route-belief')」：`start-mvp.ps1:30`。
- v3 移植会话的预算参数固定为 1000「players_[seat]=make_private_session({seat,rules,order,1000});」：`sim/private_player.h:19`（本票不改）。
- 网页的策略显示名「'v3-native':'原生 v3 棋手',」：`web/app.js:236`。
- 启动器检查按缺省策略名断言「if header['policy'] == 'v3-native':」：`tests/cw2/check_launcher.py:35`。
- 原生打印 缺省棋手的全库调用方搜索（命令与结果）：`build/pd/caller-search.txt`。练习启动器、网页显示名、启动器检查与说明文件随缺省改变；`tests/v3n` 的逐着一致与导出检查按名显式调用 `v3-native`，不随缺省改变。
- DP 独立确认结论「每次改着配对得分差 +11.20 个百分点（布局块 95% 区间 +2.30 至 +22.97），推算局均 +3.53（+0.63 至 +7.68）」见 `docs/decisions.md` 2026-12-11 条（原生打印 回执 `archive/reports/dp-dark-proof.md`）。

## 待测

- 改后练习启动一局的规则头部与策略名：本票冒烟测；能力查询须同时确认 `v3-native-proof` 可用，否则逐级回落（v3-native → T1 → flag-route）。

## 设计选择

- 回落顺序：`v3-native-proof` → `v3-native` → T1（有本机先验时）→ `flag-route`；能力查询按此顺序逐个确认。
- 网页给新策略加显示名"原生 v3＋可证胜"；回放不重跑证明（与 v3-native 相同，不伪造分项）。
- 公开导出版仍回落 T1 或 `flag-route`（私有能力缺失）。

## 主控裁定（2026-12-11，第 0 步问题卡后）

- **出厂配置必须是经确认的配置**：DP 独立确认用的是纯节点预算 25 万、深 5、不设时限；现有产品校验只许不超过 2.5 万节点且必须有时限（`sim/dark_proof.h:36`，`config/dp-dark-proof.json` 为 2.5 万节点、12 毫秒），照此切换等于发布未经确认、明显更弱的版本。新增练习用配置 `config/dp-practice.json`（深 5、25 万节点、不设时限，与确认运行一致），产品校验放宽到可接受该配置（节点上限 25 万、时限为 0 表示不设限）；`config/dp-dark-proof.json` 不动（保留实验记录的指纹）。确认运行中单着最大 1.78 秒，在 3 秒预算内；冒烟时再测 P99 与最大值并写入回执。
- **练习包带上该配置**：打包与工程检查白名单加入 `config/dp-practice.json`。
- **能力查询只用于私有策略**：启动器只对 `v3-native-proof`、`v3-native` 调 `has-policy`；内置策略（T1、`flag-route`）视为恒可用，T1 另需本机先验。

## 约束

须守 C12（尺子不变）、C15、C20。不改证明器与 v3 移植的选着；黄金日志、C1 逐字节不变。

## 做什么

1. 启动器缺省与回落顺序；网页显示名；启动器检查覆盖四种回落情形；说明文件更新。
2. 冒烟：本机缺省启动四暗练习一局，头部策略为 `v3-native-proof`、方向 `cw`；显式 `-Policy v3-native` 与 `-Policy flag-route-belief` 仍可用；公开导出回落正确。

## 验收（预登记）
1. 本机缺省为 `v3-native-proof`；四种回落情形检查通过；显式选择可用。
2. 黄金日志、C1 逐字节不变；带票 Fast 与全量检查退出 0。未通过须写复盘。

## 结构变化
- 关键席、淘汰席、碰撞／吃子／亮旗：不改选着逻辑，不适用；冒烟局记录行动顺序。
- 缓存冷／热：不引入缓存。

## 门的盲区
- 冒烟：证明能启动且缺省正确；棋力已由 DP 的独立确认给出，本票不重测。

## 范围
`start-mvp.ps1`、`README.md`、`web/app.js`、`tests/cw2/check_launcher.py`、`tests/verify/pd-practice-proof.py`、`sim/dark_proof.h`（只放宽配置校验以接受经确认的参数）、`config/dp-practice.json`、`tools/package.ps1`、`tools/check_engineering.py`、`docs/TICKET_PD.md`、`docs/REPORTS/pd-practice-proof.md`、`ops/tasks/pd-practice-proof.json`。

# 票 VW `vw-v3-wider`：v3 移植放宽候选上限（票书格式 2）

v3 的候选上限是按 Python 速度定的：只把前 10 个候选送进二手应着评估。原生移植每着约 0.6 毫秒，放宽上限的代价很小。本票用三个宽度变体检验"v3 是否在搜索之前就丢掉了好着"。方向经 Codex 商议（Gemini 登录失败，`docs/decisions.md` 同日条）。冻结的 Python v3 仍是尺子；移植的缺省行为逐着不变。

## 依据

- 移植的候选上限「const size_t cap=budget_ms>=150 ? 10 : 4;」：`private/v3_native/choice.cpp:158`；进入上限前先收前 3 个与各类代表着「for (size_t i=0;i<std::min(size_t(3),scored.size());++i) add(scored[i]);」：`private/v3_native/choice.cpp:152`。
- 移植按席位会话、预算固定为 1000「players_[seat]=make_private_session({seat,rules,order,1000});」：`sim/private_player.h:19`；会话初始化字段「struct PrivateSessionInit {」：`sim/private_session.h:11`；唯一私有策略名「inline constexpr char private_policy_name[] = "v3-native";」：`sim/private_session.h:9`。
- 原生打印 v3 移植变体从命令行到席位会话的调用链（命令与结果）：`build/vw/call-path.txt`。策略名在 `sim/decision.h:39` 识别，`sim/main.cpp:489` 回答 `has-policy`，会话在 `sim/private_player.h:19` 创建。
- 分歧点评估器在原生 v3 续局下 15 分钟每点半宽约 2.38 个百分点「15 分钟可粗筛较大信号，距 2pp 明确标准差 0.38pp，按实测需约 24 分钟和 42 个独立新布局。」：`archive/reports/nb-native-baseline.md:7`。
- 四席两队，对家同队「return seat & 1;」：`core/types.h:25`。

## 待测

- 各变体的出手率（与 v3 移植选着不同的决策占比）与出手布局数：第 1 步 5 分钟内测，不跑续局。
- 各变体每着耗时 P50/P99：第 1 步测；P99 超过 50 毫秒的变体不进入效果检查。

## 设计选择

- 三个变体：上限 20（W20）、40（W40）、不设上限（WALL，全部合法着进入二手应着评估）。只改这一个上限，信念、评分、应着评估、协议与预算都不变。新增可选策略名 `v3-native-w20`、`v3-native-w40`、`v3-native-wall`，经私有会话的初始化字段传入上限；`v3-native` 的缺省上限不变，逐着一致须复验。
- 出手率门（预登记，吸取 DP 教训）：变体须改变至少 5% 的决策、且在 32 个固定开发布局中至少 20 个出现改着，才做效果检查。
- 效果检查：每个过门的变体 15 分钟方向检查；方向最好的一个做约 25 分钟决定检查（约 42 个新布局）。

## 小规模试验

我们要的结论：放宽候选上限能否让 v3 对冻结 v3 变强、强多少。δ=4 个百分点；"明确"＝分歧点评估器的 95% 区间不跨 0，或整体落在 ±δ/2 内（每次改着的收益）。先做 5 分钟出手率与耗时测量，再 15 分钟方向检查，最后约 25 分钟决定检查；任何一步不过门即停票汇报。

## 约束

须守 C12（冻结 v3 不改不调；本票改的是移植的可选变体）、C15、C20。C01、C04、C05、C06、C07、C08、C11、C14 约束 `sim/decision.h` 的评分与搜索：本票在该文件只登记新策略名，不改评分；变体沿用 v3 自己的应着评估，不引入新叶值。

## 做什么

1. 私有会话初始化加"候选上限"字段（缺省即现值）；三个新策略名的登记与 `has-policy`；缺省 `v3-native` 与 Python v3 逐着一致复验（新种子 20 局）。
2. 第 1 步：32 个固定开发布局上测三个变体的出手率、出手布局数与耗时。
3. 过门变体各 15 分钟方向检查（原生 v3 续局）。
4. 最好变体约 25 分钟决定检查。
5. 回执写台账格式（P8）。

## 验收（预登记）
1. `v3-native` 新种子 20 局与 Python v3 逐着一致；黄金日志、C1 逐字节不变。
2. 出手率与耗时表齐全；不过门的变体记"未测效果"。
3. 决定检查结果明确（区间不跨 0，或在 ±2 个百分点内）。
4. 陷阱：变体不改信念与观察输入，HB 稀疏陷阱对 v3 会话不适用（V3N 已记）；隐藏身份置换 16/16。带票 Fast 与全量检查退出 0。未通过须写复盘。

## 结构变化
- 关键席：评估器按决定性应着来自敌方下家、对家搭档、敌方上家分标签报告。
- 淘汰席、碰撞／吃子／亮旗：沿用 v3 处理，两档分别报告。
- 缓存冷／热：不引入新缓存。

## 门的盲区
- 出手率门：抓住"几乎不改着"的变体；抓不住改着多但都无关紧要的变体（由效果检查抓）。
- 效果检查：测的是单次替换的收益；变体反复使用后到达的局面分布会变，整局收益另需确认。

## 范围
`private/v3_native`、`sim/private_session.h`、`sim/private_player.h`、`sim/decision.h`（只登记策略名）、`sim/main.cpp`（只认新名）、`tests/vw`、`tests/verify/vw-v3-wider.py`、`config/vw-v3-wider.json`、`docs/TICKET_VW.md`、`docs/REPORTS/vw-v3-wider.md`、`ops/tasks/vw-v3-wider.json`。
重算经 `python tools/cpu_lock.py -- <命令>`；DP 的预算测量可能占锁，排队即可。

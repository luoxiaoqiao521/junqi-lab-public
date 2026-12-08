# C4a 公开出身、槽位先验与代价对照

分支 `codex/c4a-prior-and-cost`，对照基线 `8765d01`。

实现和四臂审计由主控纳入分支上的 `e1e7015`，该提交同时含主控的后续票文档。本回执单独提交。

## 实现

- `OpeningMarks` 从开局占位初始化出身，随后按公开移动、碰撞结果和退场推进。守方存活时留原出身。历史中途建立且来源未知的活子保留未知标记。
- 可选先验采用 C3 的方向保留槽位计数和 Dirichlet 平滑，移动后的目标按公开出身查询。查询只在原生相容掩码内归一化。未提供先验或缺少可用出身时使用原 C2 存量权重。命令行日志在使用先验时仅记录校验指纹，重放用调用方提供的同一聚合先验核对。
- 两个因子共用一份决策与评分实现。A00、A10 使用显式否决对照，A01、A11 直接对全体合法着按原碰撞量纲排序。碰撞值保持 `+24 / +4 / −80 / 0`。
- 先验来自本机人谱，是 population 先验，不等于对手模型。全量先验的时序条件只来自公开开局及走子证据。

## 配对合同

A00 为存量加否决，A10 为人谱加否决，A01 为存量加代价，A11 为人谱加代价。复用种子 12062000–12062023 的 24 个布局族，在每个物理席位替换一名棋手。块内的布局、首手、被测席的随机流与其余三席冻结 v3 固定，v3 SHA-256 前缀为 `3a6bf250`。同一块四臂的顺序按种子与席号轮换。外部截断为第 400 手，截断保留在分母。

自然胜、和、负分别计 1、0.5、0。逐臂保留 `[A/n,(A+U)/n]`。F1 为两个先验臂均分减两个存量臂均分，F2 为两个代价臂均分减两个否决臂均分。交互项为 `A11 − A10 − A01 + A00`。分差使用每个布局块的保守端点，95% 区间按布局族固定种子重采样 6,000 次。

### 去掉否决，是否收回 −8.33 个百分点

不亮旗主实验中，A01 对 A00 的配对差为 **0.00 个百分点**，95% 布局块区间 **[0.00, 0.00]**。两臂的胜和负与未决完全相同。此前 C2 相对旧 `flag-route` 为 **−8.33 个百分点**，去掉否决在这一批配对中没有收回这段差额。

### 不亮旗主实验

24/24 个预定布局块，384 局，每臂 96 局。A00 的 96 局均与 C2 封存记录核对了布局、首手、手数、结局和各席决策数。

| 臂 | 胜／和／负／截断 | 得分率界 | 平均手数 | 140 手后未结 |
| --- | ---: | ---: | ---: | ---: |
| A00 | 22／1／73／0 | 23.438% | 179.69 | 72/96 |
| A10 | 34／3／58／1 | [36.979%, 38.021%] | 177.29 | 78/96 |
| A01 | 22／1／73／0 | 23.438% | 179.69 | 72/96 |
| A11 | 34／3／58／1 | [36.979%, 38.021%] | 177.29 | 78/96 |

| 对比 | 有限样本界（百分点） | 95% 配对区间（百分点） |
| --- | ---: | ---: |
| F1 | [+13.54, +14.58] | [+2.08, +25.52] |
| F2 | [−0.52, +0.52] | [−1.56, +1.56] |
| 交互 | [−1.04, +1.04] | [−3.13, +3.13] |
| A01 − A00 | [0.00, 0.00] | [0.00, 0.00] |

F2 和交互项区间跨零。F1 数值只描述该冻结桌、布局和预算下的配对结果。先验臂 140 手后未结的局数较多。

### 亮旗补充档

24/24 个预定布局块，384 局，每臂 96 局。A00 的 96 局同样与 C2 封存记录一致。

| 臂 | 胜／和／负／截断 | 得分率界 | 平均手数 | 140 手后未结 |
| --- | ---: | ---: | ---: | ---: |
| A00 | 25／4／64／3 | [28.125%, 31.250%] | 184.47 | 79/96 |
| A10 | 33／3／60／0 | 35.938% | 171.39 | 70/96 |
| A01 | 25／4／64／3 | [28.125%, 31.250%] | 184.47 | 79/96 |
| A11 | 33／3／60／0 | 35.938% | 171.39 | 70/96 |

| 对比 | 有限样本界（百分点） | 95% 配对区间（百分点） |
| --- | ---: | ---: |
| F1 | [+4.69, +7.81] | [−6.77, +18.75] |
| F2 | [−1.56, +1.56] | [−3.13, +3.13] |
| 交互 | [−3.13, +3.13] | [−6.25, +6.25] |
| A01 − A00 | [−3.13, +3.13] | [−6.25, +6.25] |

亮旗档四个区间均跨零。两档合计 48 个完整布局块、768 局，技术故障 0，耗时 2,024.138 秒，吞吐约 0.379 局/秒。截断均留在分母。

## 并列和可证必败审计

不亮旗规则，种子 900000–900059，各臂四席同策略 60 局。旧参考来自 C1 审计。与否决有关的并列统计按各臂实际参与排序的候选集计算。

| 策略 | 决策点 | 有并列最高分 | 最高分并列着数 | 平均分值层数 | 每决策实选可证必败 | 强制例外 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 旧 `flag-route` | 17,877 | 54.226% | 2.94753 | 9.54534 | 0.0176763 | — |
| A00 | 17,644 | 58.836% | 3.35559 | 11.6018 | 0 | 0 |
| A10 | 11,708 | 56.628% | 3.65647 | 10.9084 | 0 | 0 |
| A01 | 17,644 | 58.836% | 3.35559 | 11.9082 | 0 | 0 |
| A11 | 11,659 | 56.617% | 3.65880 | 11.1544 | 0 | 0 |

A11 的并列决策率低于 A00，仍高于旧参考。A11 每次最高分并列的着数高于这两条参考，分值层数介于两者之间。两条代价臂均允许必败候选进入排序，本审计中实选数仍为 0。

| 审计留档 | SHA-256 |
| --- | --- |
| `c4a-audit-A00.jsonl` | `db39afe1d49e6ee3ea446f54d9f7ca6fc14f9b9f13d782c4606789ab819af781` |
| `c4a-audit-A10.jsonl` | `73bc73a039b84d97c1dde8533c2f2ced5406a608efe8e3e26273fe78ce06bd66` |
| `c4a-audit-A01.jsonl` | `09725910462ba8079f1e2edd7cf9bb4535707e9927ac6ef1aed4fe370ed1802c` |
| `c4a-audit-A11.jsonl` | `b21282b0ecd595495929f41f6fc6003bce5a37ed252ee2afda39db192639f75d` |

四条旧审计与 C1 基准逐字节一致，另将 `heuristic-3-all` 与 C2 编译物比较通过。无先验的旧策略名与 C2 基准逐字节一致。A00 除输出的臂标签外与该基准完全相同。原生种子 42 黄金日志仍为 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。

## 出身与信息隔离

合成夹具覆盖开局来源、空走、攻胜、攻败、同归于尽、公开清除及故意篡改出身的阳性对照。相容掩码内概率严格为正，掩码外概率为 0，非法来源军衔请求被拒绝。每档每个臂比较 144 个对应决策根，同时对比出身数组、相容掩码、评分分量、候选序列与实际选着。

| 规则 | 臂 | 左敌／搭档／右敌暗子替换 | 本席阳性 |
| --- | --- | --- | --- |
| 不亮旗 | A00、A10、A01、A11 各自 | 16/16、16/16、16/16 | 16/16 |
| 亮旗 | A00、A10、A01、A11 各自 | 16/16、16/16、16/16 | 16/16 |

原生命令行验证 A11 模拟可复现，附正确先验时可重放和导出 review。缺参或先验指纹不符时拒绝重放。未给参数的旧入口保持原默认策略和文件行为。

## 验收

| 项 | 结果 | 核对 |
| --- | --- | --- |
| A1 旧审计 | 通过 | C1 四条逐字节一致，另测 `heuristic-3-all`。 |
| A2 黄金日志 | 通过 | 种子 42 与冻结日志逐字节一致。 |
| A3 真值隔离 | 通过 | 工程检查原断言通过，开发门禁未放宽。 |
| A4 出身传播 | 通过 | 合成夹具及双世界逐格出身一致，阳性对照有响应。 |
| A5 先验支持 | 通过 | 合成正反例覆盖掩码内严格正值、掩码外零值和非法来源。 |
| A6 隐藏真值置换 | 通过 | 四臂两档各 16/16，含本席对照。 |
| A7 先验缺省 | 通过 | 无先验的基准审计与 C2 逐字节一致。 |
| A8 四臂留档 | 通过 | 60 局 × 4 审计，指纹见上。 |
| A9 配对团队分 | 通过 | 两档各 24 块，报告 F1、F2、交互项和保守配对区间。 |
| A10 否决解释 | 通过 | 不亮旗 A01 对 A00 为 0.00 个百分点，与此前 −8.33 个百分点并列。 |
| A11 并列 | 通过 | 四臂和旧参考并列给出。 |
| A12 发布边界 | 通过 | 白名单 12 项逐项一致，包 2,329,724 字节。未纳入任何先验和检索书。 |
| A13 全量检查 | 通过 | `tools/check.ps1` 退出 0，耗时 172.120 秒。 |
| A14 时延与内存 | 通过 | 每档共用同一批决策根并交替测量四臂，记录加载时间、先验占用及峰值工作集。 |
| A15 工程预算 | 通过 | 产品代码增加 177 行、删除 43 行，净增 134 行。新文件及新函数分别在 500 行、60 行内。现存命令行总分发函数本来超过 60 行。 |
| A16 删除清单 | 通过 | 见下。 |

### 时延与内存

8 个固定种子的 A00 轨迹，四臂在同一线程轮流测同一根，计入观察、评分和选着。另测共享历史更新。表中单位为微秒。

| 规则 | 决策根 | A00 p50 / p95 | A10 p50 / p95 | A01 p50 / p95 | A11 p50 / p95 | 历史更新 p50 / p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 不亮旗 | 2,289 | 1,647.7 / 3,491.3 | 7.1 / 10.4 | 1,708.1 / 3,550.5 | 6.6 / 9.5 | 3.4 / 19.1 |
| 亮旗 | 1,326 | 1,222.4 / 2,660.7 | 7.1 / 10.0 | 1,249.2 / 2,787.5 | 6.6 / 9.2 | 3.8 / 20.0 |

先验单次加载在两次进程中分别耗时 491.9、468.3 μs。先验权重结构占 12,384 字节，两个基准进程峰值工作集分别为 3,416,064、3,354,624 字节。时延包含两条权重计算路径的差异。槽位路径读取已平滑权重，存量路径在未知接触时调用库存匹配。

### 本次删除了什么

删除原独立的 `DecisionScorer::filter_candidates` 实现。显式否决实验臂在统一候选入口生成有序候选，保留 C2 的空集回退。代价臂使用同一入口生成全部合法着。无源文件删除。

### 工程预算（产品差异）

```text
 belief/evidence.h               |  6 ++++-
 belief/opening_prior.h          | 48 ++++++++++++++++++++++++++++++++++++++++
 belief/public_history.h         |  1 +
 sim/decision.h                  | 34 ++++++++++++++++++----------
 sim/header.h                    |  3 ++-
 sim/main.cpp                    | 49 ++++++++++++++++++++++++++---------------
 sim/opening_prior_file.h        | 46 ++++++++++++++++++++++++++++++++++++++
 sim/public_policy_value_input.h |  5 +++--
 sim/replay.h                    | 13 ++++++-----
 strategy/contact_evidence.h     | 11 ++++++++-
 strategy/flag_objective.h       |  4 ++--
 11 files changed, 177 insertions(+), 43 deletions(-)
```

本地运行证据在 `build/c4a-prior-and-cost/`。`factorial.log` 记录配对运行，`factorial-fixtures.log` 记录四臂隔离夹具，`latency.log` 记录时延。四臂审计归档于 `docs/review_inputs/`。原生复核覆盖命令行入口，实际浏览器视觉效果、QQ 兼容性及独立拓扑仍待核实。本轮无需额外批准。

## 完整 check 输出

```text
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
core_smoke.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
mvp_core.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
decision_tie_audit.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
c2_evidence_tests.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
main.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
PASS public last flag, hidden flag, remaining enemy and draw priority
PASS mutual marshals: both flags revealed only in the enabled profile, next seat and undo
PASS flag routes: dark headquarters, no rank leak, last bomb, mines and last-mover lock
PASS selfplay temporary blockage, permanent retirement, flag priority and team score
PASS last-mover flag race: marshal or engineer wins by acting first; flag before cap
PASS last-mover mutual collisions: 8 cases with equal ranks and bomb, all surviving-partner combinations
PASS last-mover flag priority: 8 cases distinguish last enemy flag from a single seat exit
PASS last-mover ranks and mines: two rank contacts, friendly trap, legal enemy collision, engineer releases trap
PASS pictured graph and bottom/rail gate: four seats, 10 movable ranks, 120 ordinary stations, 80 HQ entries and exhaustion controls, camp/rail cuts, blocked engineer and post-retirement route
PASS relay paired trajectories: 24 no-trigger, 24 same-fallback, 24 receiver overrides
PASS relay actual turn: skip, opener acts again, receiver regains choice
PASS relay settlement: receiver retires and team wins; early draw and cutoff do not call selector
PASS relay invalid override rejected
PASS relay hidden-world boundary: same public history and ordered actions
PASS public relay screen: two hidden worlds, new, blocked, earlier detour, engineer only, unknown mobility
PASS public relay replies: identical opener, one still available, one blocked, one target withdrew
PASS layouts: 10000 seeds; topology invariants; collision survivor
PASS single-seat contract: elimination, team score, truncation, hidden-layout invariance
PASS partner corridor and intervening-enemy counterexample
PASS camp cutoff: column=1 rank_case=ordinary target_moves_seal=4 target_moves_press=5
PASS camp cutoff: column=1 rank_case=engineer target_moves_seal=72 target_moves_press=73
PASS camp cutoff: column=2 rank_case=ordinary target_moves_seal=10 target_moves_press=11
PASS camp cutoff: column=2 rank_case=engineer target_moves_seal=74 target_moves_press=75
PASS closed mine pattern and open-route counterexample
PASS identity visibility: four viewers, public flag, two ally groups, four worlds
PASS 69-ply clock: quiet and three collision classes, two reset modes
PASS terminal priority, invalid move, flag and external cutoff
PASS empty-wing travel and blockers, state identity, north-south team dependency
PASS single-dark profile: both wings, private opponents, both flag directions, no-move loss
PASS true/decoy HQ with and without a legal reply; same-rank masks before contact
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.38693
C2 evidence fixtures ruleset-selfplay.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
C2 evidence fixtures ruleset-selfplay-reveal.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-1fc555f6-d8dc-47ca-afd0-264a2cadd1e4
PV tactical sacrifice=1 retaliate=1 probe=1 quiet=0
PV tactical sacrifice=1 retaliate=0 probe=1 quiet=0.5
PV tactical sacrifice=0 retaliate=1 probe=0 quiet=0.5
PV tactical sacrifice=0 retaliate=0 probe=0.5 quiet=0.5
PASS public reply counterexamples branches=8 plies=81
PV expression 00 p=0.926709 vs=0.000188556 v=0.0332919 linear_p=0.472713 vs=0.501203
PV expression 01 p=0.999246 vs=0.000534075 v=0.955612 linear_p=0.512784 vs=0.461706
PV expression 10 p=0.999158 vs=0.000570447 v=0.953644 linear_p=0.492967 vs=0.480538
PV expression 11 p=0.926334 vs=0.000188424 v=0.0332688 linear_p=0.469529 vs=0.504551
PASS expression heldout_rank=4/4 linear_rank=2/4 value_rmse=0.0397944 linear_value_rmse=0.5
PASS public clock model encoding=JQPV0002 same legal moves different counter
PASS JQPV0003 action interaction reversed preferences, central square, rank update and reload
PASS public target context encoding=JQPV0004 channels=32 prior legal retained
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.82211
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-1fc555f6-d8dc-47ca-afd0-264a2cadd1e4\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-1fc555f6-d8dc-47ca-afd0-264a2cadd1e4\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.4974841
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=3B63436B540D1ACAE464D1126FAD6289C0EF89A2C599DC13B030FDCEA6586CC7
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
layout.cpp
rules.cpp
state.cpp
hypothesis_archive.cpp
正在生成代码...
PASS hypothesis public reveal, rail turns, prior moves, control, isolation and rank inventory
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
layout.cpp
rules.cpp
state.cpp
deadline_opening.cpp
正在生成代码...
PASS hypothesis teacher export games=8 roots=16 rollouts=16 unscored=0 labels=85
REPLAY PASS plies=599 result=3
PASS heuristic deterministic/legal replay and tampered explanation rejection
PASS versioned heuristics in full and dark simulation and replay, including wrong-version rejection
PASS flag route with marshal reveal, deterministic replay, review export and tampered score rejection
PASS deterministic JSONL, overwrite rejection, 9 corruption/incomplete/version cases
golden_seed42_sha256=cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d
integration_seconds=8.275
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2329724; hard limit=100000000; remaining=97670276
PASS dependency/include closure, file line budget, package whitelist; files=547 lines=65550 bytes=2329724
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.059s

OK
PASS task scope c4a-prior-into-contact-and-veto-to-cost; changed paths=33
CHECK PASS elapsed_seconds=172.1200636
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

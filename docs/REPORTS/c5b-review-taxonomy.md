# C5b 四暗复盘归因

分支 `codex/c5b-review-taxonomy`，基线 `8bff3f4`。

## 口径与轨迹

复原 C5 已锁定的种子 900000–900059，沿用不亮旗四暗规则、现役策略与原生选着入口。两臂各 60 局。先校验 `flag-route` 共 17,877 手、`flag-route-evidence` 共 17,644 手，再由原生 `review` 逐帧重放核验并导出归因。

复盘归因由 C++ 计算，只随带显式分析先验的 review 帧导出，绑定前一手的行动席和手号。M_known 使用 C1 的公开路径、碰撞、公开夺旗结算、库存匹配与碰撞账本闭包，并纳入行动席已经看见的身份。这里的相容集是原生公开约束收口时的支撑集，未穷举所有跨席底牌联合赋值。M_used 记录棋手实际读到的硬掩码。无信念分支的未知接触保留全部军衔可能。复盘台账中的局面键来自行动席可观测输入、公开掩码、规则及走法。仅保存指纹和类型计数。

类 1 在一个决策的可接触未知目标上计一次，并另报相异目标及多出的军衔位。类 2 按相同公开掩码比较所有合法着，分别使用 C4a 人谱槽位加权与 C2 存量加权的现有评分。没有改动评分值或调权重。类 3 只在保最优的已发生碰撞上标记，要求实际碰撞值低于走前公开期望。类 1 可以与另外两类重叠。

> 第 3 类不是失误，是不可约的信息代价。不得训练、不得计入棋力损失。

> 类 2 标注是裁决者相对的，本票不得把它用作任何训练目标。用评估器产出标注、再用标注训练同一评估器，只会自我强化。C4b 的训练目标另行定义。

> 任何真值派生量，在复盘里只能作独立诊断对照，不得作为「必须对真值不变」的标注的输入。

C5 的 ≤6 子真值残局输出独立的 `value_preserving` 对照。仅当 M_known 中全部存活军衔均为单值，且从这些公开信息重建的残局可以精确求解，才用公开 WDL 覆盖最终类 2。隐身份仍存在时，保持公开期望口径。无解或超预算的残局字段留空。

## 实测

### 三类归因与两套裁决

| 指标 | flag-route | flag-route-evidence |
| --- | --- | --- |
| 复盘决策 | 17,877 | 17,644 |
| 类 1 信念缺口 | 17,307／17,877 (96.81%) | 1,775／17,644 (10.06%) |
| 掩码偏宽的目标机会 | 53,786 | 3,001 |
| 多出的军衔位 | 191,388 | 12,185 |
| 类 2 主口径，C4a 人谱期望 | 15,136／17,877 (84.67%) | 8,225／17,644 (46.62%) |
| 次口径，C2 存量期望 | 13,783／17,877 (77.10%) | 577／17,644 (3.27%) |
| 主次判定分歧 | 3,035／17,877 (16.98%) | 7,652／17,644 (43.37%) |
| 类 1 与最终类 2 重叠 | 14,741 | 1,310 |
| 类 3 不确定性代价 | 19／17,877 (0.11%) | 234／17,644 (1.33%) |
| ≤6 子候选根 | 0 | 0 |
| 公开单值且精确求解 | 0 | 0 |
| 全知残局对照求解成功 | 0 | 0 |

同种子块内先计算两局缺口比例差，再对 60 个种子块重采样 6,000 次。旧旗路减证据旗路平均差为 **+87.16 个百分点**，95% 区间 **[+84.52, +89.57]**。两臂全程均未进 ≤6 子范围，绝对残局对照和公开单值覆盖在实局中均未触发，另有合成正反例。

### 撞雷四类和军衔拆分

| 策略 | 攻击子 | 总接触 | 证据排除 | 唯一合法着 | 可避免 | 计入公开期望 | 未覆盖／资源处理 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| flag-route | 工兵 | 144 | 0 | 0 | 0 | 0 | 144 |
| flag-route | 炸弹 | 29 | 0 | 0 | 0 | 0 | 29 |
| flag-route | 普通子 | 615 | 0 | 1 | 611 | 2 | 1 |
| flag-route-evidence | 工兵 | 24 | 0 | 0 | 0 | 0 | 24 |
| flag-route-evidence | 炸弹 | 45 | 0 | 0 | 0 | 0 | 45 |
| flag-route-evidence | 普通子 | 135 | 0 | 0 | 109 | 9 | 17 |

两条 C5 全明旧轨迹复算均为工兵 109、炸弹 12、普通子 0。工兵排雷和炸弹同消独立计数，不作为撞雷失误。四暗确实有普通子撞雷，按主裁决口径，旧旗路 615 次里 611 次可避免、2 次属不确定性代价；证据旗路 135 次里 109 次可避免、9 次属不确定性代价。未覆盖分别为 1 次和 17 次，旧旗路另有 1 次唯一合法着。掩码排除真实地雷两臂均为 **0**。

### 旗路跳数、角色与旗周雷

| 诊断项 | flag-route | flag-route-evidence |
| --- | --- | --- |
| 旗路退步 | 232 | 192 |
| 旗路持平 | 13,976 | 12,510 |
| 旗路前进 | 881 | 1,021 |
| 走前无相容可行计划 | 2,788 | 3,921 |
| 合格工兵存在 | 6,501 → 6,332 | 11,624 → 11,612 |
| 合格炸弹存在 | 6,346 → 6,160 | 7,745 → 7,563 |
| 合格普通子存在 | 17,877 → 17,876 | 17,644 → 17,640 |
| 有一条可证旗周无雷的可行路线 | 3,858 → 3,852 | 1,749 → 1,750 |

按 C5 固定障碍下的原生合法跳数计算，旗的目标扩为 M_known 相容点。可行目标被取下或随敌席退场时按计划完成计入前进。角色存活和可证旗周无雷各报走前与走后出现次数。未合并权重。

### 分层无目的率

| 分层 | flag-route | flag-route-evidence |
| --- | --- | --- |
| 全部 | 8,670／17,877 (48.50%) | 9,062／17,644 (51.36%) |
| 类 1 | 8,328／17,307 (48.12%) | 1,038／1,775 (58.48%) |
| 类 2 | 7,308／15,136 (48.28%) | 4,961／8,225 (60.32%) |
| 类 3 | 0／19 (0.00%) | 0／234 (0.00%) |
| 均无标签 | 99／175 (56.57%) | 3,906／8,725 (44.77%) |

沿用 C5 五个条件，旗路按相容旗逐点比较，威胁格以可见或公开唯一确定的军衔评估。类 1 可重叠，分层分母不相加。类 3 均是已发生碰撞，因此无目的着为零。

### 实战四暗里三类可复查的规划错误

按主口径，类 2 同时满足无目的判据的着法为 7,308／4,961。普通子可避免撞雷为 611／109。类 2 同时发生旗路退步为 212／104。两列依次为旧旗路和证据旗路，三个计数可以重叠。

### 台账、耗时与复算

台账为 `docs/review_inputs/c5b-error-ledger.jsonl`，120 行，SHA-256 为 `91ed231b2686f31f1799a851e3cc69653a9ff975c9f1d9cf0cfc9b319e0342a5`。每行仅保留策略名、按可观测局面键串联的对局指纹、计数和待复查键。轨迹种子不写入行。

复原约 55.190 秒。最终口径的原生重放归因及聚合耗时 86.484／96.401 秒，合计 182.884 秒，约 194.2 手／秒。峰值内存未测。

先用 `junqi simulate SEED OUTPUT config/ruleset-selfplay.json config/observation.json POLICY` 生成对应的本机轨迹，再以 `python tests/c5b_review_ledger.py --prior PRIOR` 复算。默认输入目录为 `build/c5b/trajectories/POLICY`，每局文件名为对应种子加 `.jsonl`。单局可用 `junqi review INPUT OUTPUT PRIOR` 导出，随后 `junqi replay OUTPUT PRIOR` 验算带归因的复盘。

## 验收与产物

| 项 | 结果 | 证据 |
| --- | --- | --- |
| A1 | 通过 | 四条 C1 审计逐字节复算，SHA-256 为 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。 |
| A2 | 通过 | 黄金日志 SHA-256 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。两臂种子 900000 的非 review 日志与复原文件逐字节一致。 |
| A3 | 通过 | 类 1／2／3 各有正反例、四类撞雷优先级与残差、残局公开单值正反例。 |
| A4 | 通过 | 排除真实地雷的计数两臂均为 0。 |
| A5 | 通过 | 16 个合法替换开局，固定九手共同公开前缀，每组对同一行动席复核至少三根。类 2 主次标签、局面键及掩码逐条相同，16/16；故意读真值的对照可翻转，16/16。 |
| A6 | 通过 | 两臂各 60 局原生重放验证。台账 120 行，指纹见实测。 |
| A7 | 通过 | 按攻击方军衔拆解撞雷四类及残差，旗路和分层无目的率见实测。 |
| A8 | 通过 | 旧旗路缺口率高于证据旗路，同种子块平均差 +87.16 个百分点，95% 区间 [+84.52, +89.57]。 |
| A9 | 通过 | Python 只核对轨迹和导出格式、聚合 C++ 标签并统计配对区间。 |
| A10 | 通过 | 台账与回执无真实暗子答案。未产生截图。页面归因仅在全明复盘视角显示。 |
| A11 | 通过 | 全量 check 退出 0，耗时 209.897 秒，发布白名单包 2,373,120 字节。完整输出附后。 |
| A12 | 通过 | 产品代码净增 746 行，含从测试移入裁判侧的两份共用实现。新增产品文件最长 277 行，逐个核对新增函数均不超过 60 行。 |
| A13 | 通过 | 原话与删除说明均在回执。 |

### 本次删除了什么

原 C5 的两个复盘度量头从测试目录移到裁判侧复盘模块，共用同一份跳数和精确判定实现。两道 C5 合成必胜转必负局面封存为永久夹具，核对原错误着的精确值。夹具允许之后的棋手选出更优着。没有删减棋手逻辑。

先验为本机总体布局先验，本次读取的聚合文件为 3,622 字节，SHA-256 为 `98fa59622f21b7a6d180aa8b6e7df07aad535c8b0e9b87ee254527cb0aa8ffbf`。无先验时普通 review 入口仍可使用。带归因的复盘重放须给出相同先验，篡改类 2 标签会被原生重算拒绝。复盘明细、先验及轨迹都留在本机，发布包未纳入这些数据。实际浏览器视觉、QQ 兼容性、独立拓扑验证仍待核实。本轮无需追加批准。

产品路径的 `git diff --stat --no-renames` 如下。诊断台账脚本和夹具均在测试目录。

```text
 sim/replay.h          |  46 ++++++++-
 sim/review_endgame.h  | 241 +++++++++++++++++++++++++++++++++++++++++++
 sim/review_geometry.h | 148 +++++++++++++++++++++++++++
 sim/review_taxonomy.h | 277 ++++++++++++++++++++++++++++++++++++++++++++++++++
 tools/build.ps1       |   3 +
 tools/integration.py  |  19 ++++
 web/app.js            |   7 +-
 web/index.html        |   2 +-
 web/review.js         |  19 ++++
 9 files changed, 754 insertions(+), 8 deletions(-)
```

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
full_information_bench.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
full_information_endgame_bench.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
c5b_review_fixtures.cpp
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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.4389
C2 evidence fixtures ruleset-selfplay.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
C2 evidence fixtures ruleset-selfplay-reveal.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
PASS full configuration exposes ally and enemy ranks, bright only reveals the public flag
PASS route and threat controls for visible, concealed and captured flag
PASS known answers: win=1 ply, loss=2 plies, draw=1 ply, native quiet limit 70
PASS table on/off, forward/reverse, actual table hits=1724, unresolved budget and 7-piece guards
PASS SouthNorth one-on-one exchanges=6
PASS C5 frozen lost wins 1-0 (52->51) and 1-3 (22->21)
PASS C5b hidden substitution planning/keys 16/16, truth-positive controls 16/16
PASS C5b independent gap, planning and uncertainty, mine roles and residual, oracle gate
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-4bb9bb6b-da62-45cf-8a05-8ed1dd13114a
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.83968
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-4bb9bb6b-da62-45cf-8a05-8ed1dd13114a\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-4bb9bb6b-da62-45cf-8a05-8ed1dd13114a\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.922052
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=E80D265492D8006C211714D2F439119552A6A3B31E0C6DC4AB11E10963BCEFB3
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
PASS isolated review taxonomy export, matching prior and tamper rejection
PASS flag route with marshal reveal, deterministic replay, review export and tampered score rejection
PASS deterministic JSONL, overwrite rejection, 9 corruption/incomplete/version cases
golden_seed42_sha256=cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d
integration_seconds=11.367
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2373120; hard limit=100000000; remaining=97626880
PASS dependency/include closure, file line budget, package whitelist; files=550 lines=66308 bytes=2373120
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.075s

OK
PASS task scope c5b-full-vision-review-taxonomy; changed paths=27
CHECK PASS elapsed_seconds=209.8966912
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

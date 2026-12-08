# C2 棋手接入公开证据

2026-12-06，`codex/c1-extract-belief-module`，基线 `9f9ddbe`。

## 实现与口径

- `flag-route-evidence` 从第 0 手维护一份 `PublicReplyHistory`，走子后按公开观测和碰撞结果推进。棋手只读取当席 `Observation` 与共享 `history.marks()` 快照。原生重放沿同一公开历史校验每手评分。
- 攻击未知敌子时，先按相容掩码展开碰撞结果。只有防守方获胜的接触从候选中移除。全数移除时保留原列表、增加 `forced_certain_loss`。审计的两项可避免必败指标将该例外单列。候选分值分布用剔除后的列表，接触选项的分母仍用全部合法着。
- 未知接触分用 `rank_stock(...).on_board.maximum` 减该席已公开认明的该军衔份数，按目标掩码中的剩余份数归一化。期望只采用原有碰撞值 `+24/+4/−80/0`，四舍五入写入 `exposure`。现役 `flag-route` 沿用原常数和策略名。

存量加权隐含「同军衔可交换、未知格军衔分布与剩余存量成比例」。**这是实验性占位假设，不是对真人布局的论断**。它存在的目的就是给 C3 的人谱先验一个可被超越的、不含手调常数的基线。该假设尚未验证。

## 验收

| 项 | 结果 | 证据 |
| --- | --- | --- |
| A1 棋手到达信念层 | 通过 | `strategy/contact_evidence.h` 包含 `../belief/inventory.h`，工程门禁实际通过。 |
| A2 真值闭包 | 通过 | 原 truth 断言通过，补充路径递归扫描覆盖 20 个可达文件，三个禁止入口无命中。 |
| A3 旧审计 | 通过 | 四条现役策略审计输出与 C1 基准逐字节一致，SHA-256 为 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。 |
| A4 黄金日志 | 通过 | 种子 42 原生日志与 C1 同一字节串，SHA-256 为 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。 |
| A5 剔除后必败 | 通过 | `certain_loss_moves_per_decision=0`，`share_chosen_contacts_certain_loss=0`，`forced_certain_loss=0`。 |
| A6 新审计留档 | 通过 | `docs/review_inputs/c2-audit-evidence.jsonl`，SHA-256 为 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`。 |
| A7 并列与分值层数 | 通过 | 新旧 60 局并排见下。 |
| A8 配对团队分 | 通过 | 两档各完成预定 24/24 块、192 局，无技术故障。两个分差区间均跨零。 |
| A9 换隐藏真值 | 通过 | 两档规则的左敌、搭档、右敌及本席可见身份阳性对照，各 16/16。两档各比对 144 个同观测决策根。 |
| A10 合成与冻结测试 | 通过 | 硬层、剔除正反例及全数剔除边界通过。直接与 C1 编译物核对每项评分，双档各 57,577 条。 |
| A11 时延 | 通过 | 不亮旗 2,472 个同根、亮旗 2,021 个同根。p50/p95 及历史推进成本见下。 |
| A12 全量 check | 通过 | `tools/check.ps1` 退出 0，耗时 178.030 秒。64 个头文件探针和两个规则档的 C2 夹具均通过，MSVC 编译警告 0。完整检查见附录。 |
| A13 工程预算 | 通过 | 产品与构建门禁净增 100 行，涉及文件不超过 500 行，新增和修改的函数不超过 60 行。 |
| A14 删除与假设 | 通过 | 本页已列删除项及存量加权假设。 |

## 决策审计与隔离

四暗配置 `config/ruleset-selfplay.json`，固定种子 900000–900059，四席同策略。旧策略和候选各跑 60 局。

| 指标 | `flag-route` | `flag-route-evidence` |
| --- | ---: | ---: |
| 决策点 | 17,877 | 17,644 |
| 有并列最高分的决策占比 | 54.23% | 58.84% |
| 最高分并列着法均值 | 2.948 | 3.356 |
| 分值层数均值 | 9.545 | 11.602 |
| 实选未知接触 | 3,422 | 2,924 |
| 每决策可避免的必败着 | 0.0176763 | 0 |
| 实选未知接触的可避免必败比例 | 9.234% | 0 |
| 全部候选均必败 | 未启用 | 0 |

```text
rg -n 'belief/' strategy -g '*.h'
strategy\contact_evidence.h:2:#include "../belief/inventory.h"
PASS independent recursive closure: 20 reachable repository files
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
```

合成夹具在亮旗与不亮旗规则下均输出上述两条 PASS。隔离测试固定八手共同公开前缀、规则和随机流，分别换三个外席的暗子，逐项比较评分、可选着顺序与实选。本席可见身份置换是阳性对照。60 局候选审计每手在裁判侧额外断言未知活子实际身份仍在掩码内。

用 `python -B -X utf8 tests/c2_verify_frozen.py` 从 C1 与当前代码分别编译同一测试，对固定随机轨迹上每个合法着的三个分量逐字节比对。两档各 57,577 条。文本 SHA-256 分别为 `87d5566b4d847cbd604a7bd540e18da2c416073437b19e0e0050a9f762b06466` 和 `441bfdeacbfaa4a8eb2ea0e28cf71a136dc284f81f2c2b3290c7de37449c7c2a`。

## 单席配对团队分

评测从种子 12062000–12062023 生成 24 个布局族，分别跑不亮旗和亮旗。同一布局族内固定布局到席位及首手，依次在四个物理位置各替换一个席位。被测席使用 `flag-route` 或 `flag-route-evidence`，搭档和两名对手均为冻结 v3（`3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad`）。两臂按布局及被测席号使用同一原生随机种子，调度交替执行顺序。v3 用固定计算路径、1000 ms 协议预算、5 秒传输故障界，两臂外部截断均为第 400 手。

每局自然胜、和、负分别记 1、0.5、0。截断保留于全部局数分母。每档分别计算旧、新的 `[A/n,(A+U)/n]`，用块内最保守的新减旧端点，再沿同一布局族抽样重采样 6,000 次，报告下端点 2.5% 与上端点 97.5% 分位。

| 规则 | 策略 | 胜／和／负／截断 | 已终局得分 A | 得分率界 | 平均手数 | 140 手后未结 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 不亮旗 | 旧 | 29／3／64／0 | 30.5 | 31.77% | 166.48 | 66/96 |
| 不亮旗 | 新 | 22／1／73／0 | 22.5 | 23.44% | 179.69 | 72/96 |
| 亮旗 | 旧 | 25／2／69／0 | 26.0 | 27.08% | 166.76 | 66/96 |
| 亮旗 | 新 | 25／4／64／3 | 27.0 | [28.13%, 31.25%] | 184.47 | 79/96 |

| 规则 | 新减旧有限样本界（百分点） | 按布局族重采样的 95% 区间（百分点） | 块差端点方差（每局得分平方） |
| --- | ---: | ---: | ---: |
| 不亮旗 | −8.33 | [−18.23, +1.56] | 0.06069 |
| 亮旗 | [+1.04, +4.17] | [−7.29, +14.06] | [0.04472, 0.06205] |

两档区间均跨零。每档计划与实际都是 24 块，每臂在每个物理被测席各 24 局。每档各布局族中的首手席 0／1／2／3 分布为 8／6／6／4。独立复核了全部 384 条单局回执、同块布局指纹与首手一致性，以及上述界和区间。两档合计耗时 1,032.583 秒，吞吐 0.372 局/秒，技术故障和未完成的块均为 0。

本地 `panel.json` 与 `summary.json` SHA-256 分别为 `93f90941232eab578bbf0a78f12135e1ce2b40d89fded86e922c643c99514b91`、`6c6e388eb772c8fcc22d6b390f950e92fc18ea1923e10baeca5b18f838790795`。

## 时延、吞吐和峰值内存

四暗审计 60 局、17,644 个决策，耗时 52.633 秒，约 1.14 局/秒。标准构建独立复跑耗时 59.799 秒，归档输出逐字节一致。审计包含候选评分分布、碰撞证据和硬层核对。峰值内存未测。

原生同根时延用 `build/c2_evidence_tests.exe <规则> --latency` 测量。每档从 8 个固定种子的旧策略轨迹取根。同一线程在每个根交替先测新或旧，计入观察投影、评分准备、候选过滤和选着，另计公开历史推进。下表单位为微秒，整个双档测量耗时 5.181 秒。

| 规则 | 决策根 | 旧 p50／p95 | 新 p50／p95 | 推进一步 p50／p95 | 新加上此前一步推进 p50／p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 不亮旗 | 2,472 | 5.7／8.1 | 981.7／2,227.6 | 3.5／19.0 | 987.5／2,230.2 |
| 亮旗 | 2,021 | 5.9／8.3 | 887.7／2,122.2 | 3.6／19.0 | 895.7／2,126.6 |

## 工程预算

`git diff --cached --stat -- strategy sim tools/build.ps1` 的产品及门禁差异如下。原生重放中旧有的诊断段抽成 `ReplayEvidenceDiagnostics` 后，`replay()` 为 43 行。对三份合成日志、各四个诊断席逐字节比较拆分前后输出，另验证新策略日志的公开模型重放 64 条评分一致。

```text
 sim/decision.h                  |  36 +++++++++++---
 sim/main.cpp                    |   6 ++-
 sim/public_policy_value_input.h |   4 +-
 sim/replay.h                    | 107 +++++++++++++++++++++++-----------------
 strategy/contact_evidence.h     |  47 ++++++++++++++++++
 strategy/flag_objective.h       |  13 ++---
 tools/build.ps1                 |   7 ++-
 7 files changed, 160 insertions(+), 60 deletions(-)
```

## 本次删除了什么

删除决策审计里重复实现的碰撞结果位集合循环，改调用 `belief/evidence.h` 的同一原语。已知碰撞分值集中到共用函数，原常数保留。无文件删除。

## 已知差异与产物

- 新策略在命令行可确定性模拟、重放和导出 review，亮旗/不亮旗种子 42 已实测并拒绝被改写的评分。当前浏览器的评分记录允许列表尚不识别新标签。QQ 兼容性和独立拓扑仍待验证。
- `visible_intercept` 仍在裁判侧。C2 只接入未知接触项。
- 代码位于 `strategy/` 和 `sim/`，验收程序与配对执行器位于 `tests/`。审计 JSONL 位于 `docs/review_inputs/`。本地复跑证据位于 `build/c2-evidence/`，其中 `pairs/panel.json` 是冻结的输入清单，`pairs/summary.json` 和单局回执记录布局指纹、首手、被测位置、两臂与实际结果。
- 本轮无需新增批准，分支的合并决定由主控负责。

## check 完整输出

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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.62778
C2 evidence fixtures ruleset-selfplay.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
C2 evidence fixtures ruleset-selfplay-reveal.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-ec76ff03-c0cd-489e-ba5f-822b2488f715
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.87359
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-ec76ff03-c0cd-489e-ba5f-822b2488f715\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-ec76ff03-c0cd-489e-ba5f-822b2488f715\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.7700195
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=13DD8C3E1F924CD1136448B928A51521D64B0345A587BFEE3DCD00721B8F5D2E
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
integration_seconds=8.809
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2320458; hard limit=100000000; remaining=97679542
PASS dependency/include closure, file line budget, package whitelist; files=542 lines=64774 bytes=2320458
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.060s

OK
warning: in the working copy of 'docs/decisions.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'ops/CONTINUE.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'ops/progress.json', LF will be replaced by CRLF the next time Git touches it
PASS task scope c2-player-reads-evidence; changed paths=29
CHECK PASS elapsed_seconds=178.0303594
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

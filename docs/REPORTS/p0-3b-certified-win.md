# P0-3b 末敌旗终胜认证

分支 `codex/p0-3b-certified-win`，基线 `6778f64`。复核推翻原票的单条件诊断，按 §6 停止后获得 §8 裁定，随后实现独立策略 `flag-route-certified`。全程离线，未下载安装依赖。证据口径及授权见[票书 §8](../TICKET_P0_3B.md#8-2026-12-06-订正2-的机制诊断被实测推翻)。

## 实现与信息边界

新策略沿用 `flag-route-evidence` 的库存或可选人谱先验、候选过滤和权重。它另外维护 P0-3 所用的公开战损账本，普通接触仍只读原有轻量掩码。只在最后一敌席有可合法接触的暗总部、规则允许去旗结算且胜负优先时，用公开账本细化旗的相容掩码。恰为单值旗的目标进入原有 10000 分终胜分支。强化只适用于四席且记录公开退场原因的规则档，旧策略仍通过原路径。新名称存于对局头，逐帧评分说明沿用原评分族标签。实现入口见 [DecisionHistory](../../sim/decision.h)、[FlagObjective](../../strategy/flag_objective.h) 和[重放校验](../../sim/replay.h)。

认证逐项只读取公开占位与轮转、已亮军旗、原生合法着、公开碰撞结果及已走完一手的公开退场原因。退场原因由 `settlement_json` 写入同手日志，强证据路径检查这一记录契约。细化前剥离当前席私牌，只让公开旗进入账本匹配和约束传播。W1 枚举读取公开退场席和行动者观察内合法使用的己方军衔。裁判在选着之后检查真值并试走，核验认证的目标确为旗且落子当手取胜。先验和碰撞估值都不参加认证。若公开约束保留真实军衔，单值 `{Flag}` 必为真旗。本票用原生对局断言检验该推论，并用换隐藏真值和阳性对照检查隔离。[公开历史](../../sim/public_reply_history.h) · [结算字段](../../sim/log.h) · [夹具与冻结根复核](../../tests/p0_3b_certified_win.cpp)

## 原诊断复核

用原生 `replay` 校验 P0-3 的 120 条既有四暗轨迹。在相同前缀上复用 P0-3 的 W1 枚举，同时维护 P0-3 复盘硬证据与现役棋手实际消费的轻量公开证据。对每个 W1 根测哪一路能将合法终胜目标钉成旗，并用原生候选过滤复核拟议单条件的触发范围。真值只在选着诊断之后核对候选目标身份。零新对局、零轨迹复原。

| 同根统计 | 旧旗路 | 证据旗路 |
| --- | ---: | ---: |
| 原生回放局数／手数 | 60／17,877 | 60／17,644 |
| W1 根／原实选 | 295／1 | 181／1 |
| 漏选根中，轻量掩码已有单值旗且假设启用库存期望时暴露项为 +24 | 50 | 0 |
| 漏选根中，仅复盘口径能证旗 | **244** | **180** |
| 其他漏选根 | 0 | 0 |
| 用现有轻量证据代入拟议单条件能认出的 W1 根 | 51（给旧旗路提供证据的反事实） | **0** |
| 复盘单值旗终胜候选的真值不符／候选数 | 0／369 | 0／255 |
| 轻量单值旗终胜候选的真值不符／候选数 | 0／91 | 0／0 |

旧旗路在 294 次漏选中有 **244 次（82.99%）**缺少拟议条件所需的单值掩码。其余 50 次（17.01%）可由轻量证据钉住，但旧旗路实选时 `evidence == nullptr`，这些未知接触实际用 `22 − 3 × 军衔`。表里的 +24 是让证据策略回看同根时的暴露项。证据旗路的 **180 次漏选全属复盘能证、棋手证据不能证**。

## §2 的差异

`public_terminal_flag` 确实要求 `rank_at(to) == Flag`，而四暗观察只透露已亮旗。问题还出在它前面的证据来源。生产路径经 `sim/main.cpp:70` 传 `history->marks()`，且 `sim/decision.h:44` 的 `decision_history` 默认不跟踪完整碰撞账本。P0-3 的 `tests/p0_3_conversion.cpp:289` 启用完整碰撞账本，传已记录的旗结算，再经 `sim/review_taxonomy.h:10` 调用 `for_actor` 跑全席库存和账本细化。两个掩码在实测根上不同。仅把现役轻量掩码换入终胜函数，在证据臂 **181 根上触发 0 次**，无法达到 A1 的 181/181。

C3 A3 夹具验证的是先验支撑与平滑，C5b 的零值只检验真雷未被排除。原机制核查额外用裁判侧真旗核对了 624 个复盘候选，其中不符为 0。

## 冻结根验收与同种子复测

用原策略和原种子的分席共用随机流，逐手核对两臂共 35,521 次原实选。每到一根，复制该手走前的随机状态交给新策略，继续按历史实选推进冻结轨迹。证据臂 181 个 W1 根上都选中可证终胜着，181 个根都含合法夺旗终胜着，非夺旗例外清单为空。新策略共发出 181 次认证，裁判核对真旗和当手取胜均通过。无证据旧旗路仍为 1／295。验收复盘没有生成新对局。

同种子复测重跑原证据臂的 60 个种子，逐局核对先手、开局布局、规则和观察配置。60 局均用原生重放验证。固定 W1 队列以旧轨迹首次 W1 的行动队为胜负视角，全组按队 0 视角报告。

| 队列 | 旧证据旗路胜／和／负／截断 | 新策略胜／和／负／截断 | 旧／新静步和 |
| --- | ---: | ---: | ---: |
| 固定旧 W1 队列，6 局 | 1／5／0／0 | **6／0／0／0** | **5／0** |
| 各自实际出现 W1 的队列，各 6 局 | 1／5／0／0 | 6／0／0／0 | 5／0 |
| 全组各 60 局，队 0 视角 | 0／58／2／0 | 3／53／4／0 | 58／53 |

同种子终局复测和原生对账耗时 74.469 秒，约 0.81 局／秒。该观测描述这批全席使用同一策略的对局。

## 验收记录

| 项 | 状态 | 证据 |
| --- | --- | --- |
| A1 | 通过 | 新策略在证据臂冻结的 W1 根上实选 181／181，非夺旗例外 0。 |
| A2 | 通过 | C1 四条审计逐字节一致，SHA-256 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。C2 无先验审计逐字节一致，SHA-256 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`。 |
| A3 | 通过 | 种子 42 黄金日志 SHA-256 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。 |
| A4 | 通过 | 旧旗路 17,877 手逐条复现，295 个 W1 根仍为 1／295。 |
| A5 | 通过 | 新策略 181 次旗认证经裁判检查，目标军衔错误 0，落子后未胜 0。 |
| A6 | 通过 | 16／16 组换敌旗与假总部藏牌，碰撞与静步公开前缀一致，实际选着一致。故意注入真旗的阳性对照 16／16 翻转实选。 |
| A7 | 已观测 | 固定 W1 六局由 1 胜 5 和变为 6 胜，静步和由 5 局变为 0。全 60 局的各队胜、和与截断见上表。 |
| A8 | 通过 | `pwsh -NoProfile -File tools/check.ps1` 退出 0，219.206 秒。包白名单通过，包 2,375,680 字节。完整输出见下。 |
| A9 | 通过，主线刷新待合并 | 用原生程序通过 `tools/state.py` 的 `--write` 与 `--check`，仅将输出重定向到临时快照。5 组冻结比较全部一致，旧 C5 两臂仍为 17,877／17,644 手。8 项状态门禁夹具通过。仓库的 `ops/state.json` 由主控在合并后刷新。 |
| A10 | 通过 | 产品代码 83 行新增、15 行删减，净增 68 行。本票文件及函数均符合 500／60 行预算。 |
| A11 | 通过 | 删除清单见下。 |

新版 60 局无先验审计 SHA-256 为 `a14d1b9a2d5154e21c842bb5b24d9c42c6c858e7b61ed7cc15a5bb9375f34281`。618 字节，已逐字节核对暂存区。临时状态快照 2,163 字节，写入耗时 123.883 秒，校验耗时 113.991 秒。[新版冻结审计](../review_inputs/p0-3b-audit-certified.jsonl)

本机原诊断源与聚合日志分别为 `build/p0_3b_mechanism_probe.cpp`、`build/p0_3b_mechanism_probe.log`。原诊断耗时 63.957 秒，约 1.88 局／秒、555 根／秒。最终冻结根验收耗时 130.274 秒，约 0.92 局／秒、273 根／秒。完整峰值内存未测。日志只收录回放终局及聚合计数。QQ 目标房、真实浏览器视觉和独立拓扑仍未验证。本票不需新增批准。

冻结根与终局复测由 `python -B tests/p0_3b_certified_win.py --follow-up <新输出目录>` 复算。不给出 `--follow-up` 时只跑冻结根。

## 本次删除了什么

移除 P0-3 验收诊断中重复构造公开旗结算事件的代码，诊断和新策略复用同一投影。未删除文件或旧策略入口。

## 全量 check 完整输出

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
p0_3_conversion.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
p0_3b_certified_win.cpp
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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.56654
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
PASS P0-3 counter_loss_after_window
PASS P0-3 draw_after_window
PASS P0-3 truncated_after_window
PASS P0-3 last_mover_vs_pinned_flag, W2a projections, no-window win/loss, public oracle teams
PASS P0-3 hidden swaps 16/16; truth-reading controls 16/16
PASS P0-3b hidden swaps 16/16; truth-injecting controls 16/16; collision and quiet public prefix
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-164e483d-2628-450e-a0b2-ee5980aef727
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.91855
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-164e483d-2628-450e-a0b2-ee5980aef727\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-164e483d-2628-450e-a0b2-ee5980aef727\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.890928
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=AE6BA06DBD33A3AAFD65566E3EFBFA418383198B45558D64B24919DD77CF46BB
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
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=1.551
integration_seconds=13.300
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2375680; hard limit=100000000; remaining=97624320
PASS dependency/include closure, file line budget, package whitelist; files=551 lines=66636 bytes=2375680
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.085s

OK
PASS task scope p0-3b-certified-win-recognition; changed paths=23
CHECK PASS elapsed_seconds=219.2058904
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

# T1 对局实时公开信念

## 开跑前登记

预定对比为 `flag-route-belief` 减 `flag-route-certified`。两臂可选先验使用与 T0 相同、SHA-256 为 `98fa59622f21b7a6d180aa8b6e7df07aad535c8b0e9b87ee254527cb0aa8ffbf` 的本机槽位聚合先验。对家与两敌席均为冻结 v3 `3a6bf250`。不亮旗和亮旗各跑完整迭代面板 79 个布局族，每族每臂四席轮换，共 1,264 局。首席和局内随机流按 T0，同配置与同种子内比较。按种子加被测席奇偶交换两臂的运行顺序。第 400 手仍未自然终局保留为未知。晋升面板使用 0 次。

隐身份真值只在隔离夹具与裁判侧核验读取。两臂每个决策都检查实时公开域是否保留全盘存活真值。冻结认证臂额外维护一条仅为核验的实时证据副本，选着依旧走冻结路径。任意排除真值立即记录档、种子、被测席、手数与公开节点并停止。每局原子落盘，重启只复用完整八局块，残块保留在本机证据区并从头补块。提交只保留汇总与脱敏逐局计数。

团队分按 T0 分别计算胜 1、和 0.5、负 0、未知上下界 0／1。95% 区间按每档布局族对成对差的截断上下端点作 6,000 次整块 bootstrap。按实际完整块报告，区间跨零写不确定。在对局期间不改变面板、对手、停止线或分析方法。以 T0 吞吐估约 54 分钟，面板脚本单次预算 85 分钟，完整时间受本票 150 分钟软上限约束。

每个被测席决策同时记录 `game_scorer` 构造加选着，以及加上自上次己方决策以来的生产版公开跟踪开销。p50/p95 按最近秩。三席 v3 进程、通信、裁判真值断言及只为核验的实时副本开销不纳入决策时延。

冻结根诊断读 C5b 的 60 条不亮旗证据臂轨迹，逐手校验原实选。信念缺口沿用 C5b 指标，分母为决策，出现至少一个己方可合法接触的未知敌目标，其实时掩码含复盘没有的军衔位，则计一次。W1 分母沿用 P0-3b 的 181 根。180 是原证据臂漏选数，0/181 是实时掩码可直接认出的根数。两项分开报。

## 实现与信息边界

核对了票书所指的三个位置。旧实时路径在碰撞前只约束参与碰撞的两席。复盘按需约束全部席位，旧捕获账本仅在历史碰撞域收窄时再跑一轮库存。原末敌旗护栏持有一个独立的公开结算追踪器，普通接触仍用轻量掩码。

新增实时模式复用已有的公开路线约束、碰撞支持集、库存匹配及棋子索引。每次公开事件后，对所有原始棋子的域交替施加历史碰撞与逐席库存约束，直到没有域继续收缩。库存包括存活子、碰撞阵亡子和非碰撞方式退场的棋子。已经发生的旗结算限定被吃子的旗身份。耗尽退场限定当时不能离格的棋子。无合法着退场与跳席用碰撞后、席位清除前的更堵公开棋盘作保守筛选。席位清除只会增加同一剩余棋子的合法着，因此筛掉在更堵的棋盘上已有合法着的军衔。每席私牌仍只进入该席原观察，跨席共享的跟踪器只接收公共输入。

新模式只替换 `flag-route-belief` 送给评分的证据。末敌旗的原认证护栏、评分值、先验、候选过滤和旧策略版本均沿用。公开结算字段仅在需要的新策略日志或已记录该字段的旧规则档导出，重放在消耗新模式时检查字段。变更不声称求出所有可能世界。固定点只覆盖实现中的公开约束。

## 冻结根检查

| 诊断 | 旧证据旗路 | 新实时信念 |
| --- | ---: | ---: |
| 原实选及缺口检查分母 | 17,644 | 17,644 |
| 至少一个合法未知敌目标的掩码宽于旧复盘 | 1,775（10.06%） | 0（0.00%） |
| 至少一个合法未知敌目标的掩码严于旧复盘 | — | 372（2.11%） |
| W1 根上实时掩码直接证明目标为旗 | 0／181 | 181／181 |

原护栏在 181 个根全部触发，直接证明与护栏重合 181 个，只有实时路径或只有护栏的根各 0。新策略选中 181 个可证胜着，裁判核验的认证非旗数为 0。当前评分仍由原护栏把合规夺旗送进终胜分支，本票未改变终胜量纲。冻结轨迹零新增。372 个更紧决策描述新旧约束包的合效应，未对其中某一条约束单独归因。

不亮旗、亮旗分别进行 16 组敌旗与备用总部藏牌交换。保持公开碰撞与静步、被测席观察及随机流一致，两档掩码和实选各 16／16 符合隔离。破坏隔离的阳性对照中，向被测席注入真实旗位，两档各 16／16 改变可见掩码及实选总部。

## 迭代面板

| 档 | 块数 | 实时信念−认证旗路的有限差界（pp） | 95% 整块区间（pp） |
| --- | ---: | ---: | ---: |
| 不亮旗 | 79/79 | [-0.47, +0.79] | [-2.22, +1.90] |
| 亮旗 | 79/79 | [-0.32, -0.32] | [-1.27, +0.63] |

两档区间均跨零，对冻结 v3 的得分变化仍不确定。晋升面板使用 0 次。

| 档／策略 | 胜／和／负／截断 | 得分率有限界 | 全席决策断言 | 存活棋子秩断言 | 被测席时延样本 | 原生选着 p50／p95（ms） | 含持续跟踪 p50／p95（ms） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 不亮旗／认证旗路 | 114／4／196／2 | [36.71%, 37.34%] | 56,403 | 3,352,554 | 13,314 | 0.014／0.021 | 0.079／0.139 |
| 不亮旗／实时信念 | 114／5／195／2 | [36.87%, 37.50%] | 56,299 | 3,346,003 | 13,357 | 0.014／0.020 | 0.228／0.322 |
| 亮旗／认证旗路 | 104／6／206／0 | [33.86%, 33.86%] | 57,554 | 3,411,241 | 12,604 | 0.015／0.024 | 0.081／0.142 |
| 亮旗／实时信念 | 103／6／207／0 | [33.54%, 33.54%] | 57,334 | 3,403,006 | 12,567 | 0.015／0.024 | 0.228／0.329 |

两档共 1,264 局，对全席 227,590 个决策检查了 13,512,804 个存活棋子域，排除真实军衔 0 次。认证臂按逐局布局、首席、胜负、局长、退场原因及分席手数和 T0 逐项核对。认证臂时延取自本轮重跑，真值检查及并行维护的诊断副本未计入棋手时延。

含持续跟踪的 p95 在不亮旗增加约 0.184 ms，在亮旗增加约 0.187 ms。原生选着本身的 p95 差异低于 0.001 ms。

面板进程墙钟 3,365.026 秒，含构建和汇总，平均 0.376 局/秒。完成局的逐局计时合计 3,355.915 秒。
2026-12-07T03:47:42.0756815Z 读取 Python 驱动累计峰值工作集 31.6 MiB。包含裁判及三席 v3 的完整进程树峰值未测。

[逐局冻结件](../review_inputs/t1-live-panel.jsonl) SHA-256 为 `2af6200b70e0f2e4ce65c35a10d763b23ee0d783241b91afeeda985c2bea49b3`。逐局缓存与归档、认证基线、分析汇总全部重新核对。[机器汇总](../review_inputs/t1-live-summary.json)

## 验收

| 项 | 结果 | 证据 |
| --- | --- | --- |
| A1 | 通过 | C1 四条、C2 及 P0-3b 夹具逐字节一致，黄金日志哈希一致。 |
| A2 | 通过 | 禁改目录零差异，原证据、复盘、认证行为及既有夹具通过。 |
| A3 | 通过 | 暗／亮各 16/16 换真值不变，阳性对照各 16/16 翻转。 |
| A4 | 通过 | 227,590 决策，13,512,804 存活秩断言，排除真实军衔 0。 |
| A5 | 通过 | 同 17,644 手旧缺口 10.06%，新缺口 0%。 |
| A6 | 通过 | 直接证明 181/181，与旧护栏重合 181，实选 181。 |
| A7 | 通过 | 见每档实际块数、配对差界及区间。 |
| A8 | 通过 | 双档、双臂原生选着及含持续跟踪 p50/p95，分母与计时边界见表。 |
| A9 | 通过 | 全量 check 退出 0，所有冻结探针通过，合并后快照由主控刷新。 |
| A10 | 通过 | `belief/` 与 `sim/` 新增 122 行、删除 10 行、净增 112 行。手工复核新增修改函数与文件符合 60／500 行，删除清单见下。 |

- `c1_audit_sha256` 为 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。
- `c2_no_prior_audit_sha256` 为 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`。
- `p0_3b_certified_audit_sha256` 为 `a14d1b9a2d5154e21c842bb5b24d9c42c6c858e7b61ed7cc15a5bb9375f34281`。
- `golden_seed42_sha256` 为 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。

新策略原生 `simulate` 与 `replay` 在标准及亮旗配置的种子 42 成功，删除公开结算标志的日志被拒绝。全量检查墙钟 224.598 秒，发布包 2,379,776 字节。构建时环境未解析到 `vswhere.exe`，仓库使用既有显式 MSVC 路径完成检查。

## 本次删除了什么

删除的是新模式接线处的旧写法，原函数继续为旧策略提供相同行为。没有删除文件、旧策略、规则配置或冻结夹具。

## 未确认项与批准

未覆盖所有规则变体、浏览器实际视觉、QQ 兼容性与独立拓扑。完整进程树峰值内存未测。本轮未联网、未安装依赖。合并由主控决定。

## 全量 check 输出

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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.80722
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
PASS T1 hidden swaps 16/16; truth-injecting controls 16/16; collision and quiet public prefix
PASS T1 hidden swaps 16/16; truth-injecting controls 16/16; collision and quiet public prefix
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-0565c27a-bf7e-4b32-8cc1-5defaf875767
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.90452
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-0565c27a-bf7e-4b32-8cc1-5defaf875767\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-0565c27a-bf7e-4b32-8cc1-5defaf875767\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.7560105
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=2F690D5EF972178245CD832E3DD237E23D9C0D5229F5CD001D718CC67BC1AE5E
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
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=1.576
integration_seconds=12.890
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2379776; hard limit=100000000; remaining=97620224
PASS dependency/include closure, file line budget, package whitelist; files=551 lines=66764 bytes=2379776
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.066s

OK
PASS task scope t1-live-belief; changed paths=21
CHECK PASS elapsed_seconds=224.5975479
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

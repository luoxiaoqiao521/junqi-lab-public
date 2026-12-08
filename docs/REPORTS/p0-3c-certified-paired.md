# P0-3c 三臂同族配对

分支 `codex/p0-3c-certified-paired`，基线 `f82f261`。本票评测冻结棋手的单席替换效果。主档为不亮旗，亮旗补充档在开跑前一并锁定。两档各 24 个既有布局族，使用种子 12062000–12062023。每族对四个物理席分别替换该席，固定先手、布局、被测席随机流及其余三席。搭档与两敌手均为冻结 v3，完整 SHA-256 为 `3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad`。布局族是重采样单位，这批布局既用于历史试验，结论限本面板。

A 为 `flag-route`，B 为 `flag-route-evidence`，C 为 `flag-route-certified`。B 与 C 从同一路径读取同一份 C4a 人谱槽位先验，SHA-256 为 `98fa59622f21b7a6d180aa8b6e7df07aad535c8b0e9b87ee254527cb0aa8ffbf`。每个被测席的三臂运行次序随种子和席位轮换。重复利用 C4a 的裁判与冻结 v3 协议，每轮优先比对封存的布局及首手，另将 B 的终局与逐席决策数同 A10 封存数据核对。实验代码见[三臂运行器](../../tests/p0_3c_certified_paired.py)与[原生观测器](../../tests/c2_evidence_match.cpp)。

胜、和、负对被测席所在队分别计 1、0.5、0。第 400 手外部截断及原生未决均保留在分母。逐臂有限样本界为 `[A/n,(A+U)/n]`。配对差先按布局族求最保守与最乐观差，再以同一抽样种子 787003 对整族重采样 6,000 次。下边界的第 2.5 百分位与上边界的第 97.5 百分位组成区间。三对比区间分别报告，块内四席不充当独立样本。

运行命令为 `python -B -X utf8 -u tests/p0_3c_certified_paired.py --reveal`。它使用本机的 C4a 布局族封存记录及冻结 v3 校验每场配对。`--summarize --reveal` 只从已封存的记录重算结果。

W1 与各里程碑只在被测席行动前计数。原生观测器逐手累计与 P0-3 同口径的公开证据，复用 W1、W2 和二打一净子差分层。净子差报告首次达到二打一且净子差 ≥5 的根，另列沿用 P0-3 W3 首根分层的统计。走前手号从 0 起计，分位数只在命中局中计算。W1 实选经裁判验证确实当手取胜。统计产生在裁判侧，冻结棋手仍由既有输入与选着入口运行。

## 不亮旗主档

24/24 块，288 局，每臂 96 局。技术故障 0。

| 臂 | 胜／和／负／截断 | 团队得分率界 | 静步和 | 手数均值／p50／p90／最大 | 140 手后未结 |
| --- | --- | ---: | ---: | --- | ---: |
| A | 29／3／64／0 | 31.771% | 3/96（3.125%） | 166.48／158.5／228／344 | 66/96 |
| B | 34／3／58／1 | [36.979%, 38.021%] | 3/96（3.125%） | 177.29／172.5／219.5／400 | 78/96 |
| C | 35／2／58／1 | [37.500%, 38.542%] | 2/96（2.083%） | 176.54／172.5／215.5／400 | 78/96 |

| 配对对比 | 有限样本差界（百分点） | 95% 布局族区间（百分点） | 上下界的块间方差（队分平方，低／高） |
| --- | ---: | ---: | ---: |
| C−B | [−0.521, +1.563] | [−3.125, +4.167] | 0.003368／0.003142 |
| B−A | [+5.208, +6.250] | [−6.771, +17.708] | 0.093637／0.089674 |
| C−A | [+5.729, +6.771] | [−6.771, +18.229] | 0.097798／0.093722 |

三个区间均跨零。证据族超过常数基线的点估计为正，同批数据仍不足以确定收益。累计对比 C−A 同样跨零。

| 臂 | 被测席决策 | W1 局数 | W1 根数 | 含夺旗终胜着的根 | 实选 W1 | 触发末敌旗认证 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 3,192 | 4/96 | 51 | 51 | 1/51 | 0 |
| B | 4,050 | 9/96 | 78 | 77 | 8/78 | 0 |
| C | 3,982 | 9/96 | 10 | 9 | 9/10 | 9 |

C 的认证机会为 9/96 局，实际触发 9 次。B→C 有 1 局和转胜，其余 95 局的终局类别相同。未触发认证的 87 个配对在终局、手数、逐席决策数及结束原因上均一致。C−B 有观察到的生效机会，整批队分效应仍不确定。C 选择终胜后对局结束，重复根由 B 的 78 根下降到 C 的 10 根，局级机会分母仍为 9/96。

**C 的 W1 实选未满分。** 种子 12062013、被测席 2、走前第 348 手有一个可证耗尽末敌活动子的终胜根，缺少夺旗终胜着。C 漏选该根。所有含夺旗胜着的 9 个根均实选并当手取胜。全口径计数保留 9/10。

| 里程碑 | A 命中局及分位 | B 命中局及分位 | C 命中局及分位 |
| --- | --- | --- | --- |
| W1 | 4，116／187.25／218／231.5／243.2／251 | 9，158／172／194／208／242.4／348 | 9，158／172／194／208／242.4／348 |
| W2 | 6，94／129／145.5／170.25／202.5／231 | 6，119／138.5／151／162／188／211 | 6，119／138.5／151／162／188／211 |
| 二打一净子差 ≥5 | 18，60／66／104.5／136.75／164.9／188 | 34，49／86.75／113／155.75／178.8／328 | 34，49／86.75／113／155.75／178.8／328 |

分位依次为最小、p25、p50、p75、p90、最大。本档首次达到净子差 ≥5 的走前根均与 P0-3 的 W3 首根归入 ≥5 层的计数一致。

## 亮旗补充档

24/24 块，288 局，每臂 96 局。技术故障 0。

| 臂 | 胜／和／负／截断 | 团队得分率界 | 静步和 | 手数均值／p50／p90／最大 | 140 手后未结 |
| --- | --- | ---: | ---: | --- | ---: |
| A | 25／2／69／0 | 27.083% | 2/96（2.083%） | 166.76／161.5／225.5／323 | 66/96 |
| B | 33／3／60／0 | 35.938% | 3/96（3.125%） | 171.39／173／225／248 | 70/96 |
| C | 33／3／60／0 | 35.938% | 3/96（3.125%） | 171.39／173／225／248 | 70/96 |

| 配对对比 | 有限样本差界（百分点） | 95% 布局族区间（百分点） | 上下界的块间方差（队分平方，低／高） |
| --- | ---: | ---: | ---: |
| C−B | [0.000, 0.000] | [0.000, 0.000] | 0.000000／0.000000 |
| B−A | [+8.854, +8.854] | [−2.604, +20.833] | 0.088966／0.088966 |
| C−A | [+8.854, +8.854] | [−2.604, +20.833] | 0.088966／0.088966 |

B−A 与 C−A 的区间跨零。C−B 的区间退化为零，因为 96 个配对的已观察队分逐对相同。

| 臂 | 被测席决策 | W1 局数 | W1 根数 | 含夺旗终胜着的根 | 实选 W1 | 触发末敌旗认证 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 3,190 | 5/96 | 42 | 42 | 3/42 | 0 |
| B | 3,550 | 9/96 | 9 | 8 | 9/9 | 0 |
| C | 3,550 | 9/96 | 9 | 8 | 9/9 | 2 |

C 在 9/96 局遇到 W1，全部选中。末敌旗认证触发 2 次，B 在对应两局也当手选中 W1。未触发的 94 对在终局、手数、逐席决策数及结束原因上均一致。本档观察到了认证触发机会，遇到的 W1 中没有 B 漏选而 C 兑现的配对。零差只描述本面板的结果。

| 里程碑 | A 命中局及分位 | B 命中局及分位 | C 命中局及分位 |
| --- | --- | --- | --- |
| W1 | 5，143／151／169／176／187.4／195 | 9，127／154／183／205／211.6／226 | 9，127／154／183／205／211.6／226 |
| W2 | 6，131／144.25／164.5／173.5／184.5／193 | 6，119／142.75／146.5／151／154.5／157 | 6，119／142.75／146.5／151／154.5／157 |
| 二打一净子差 ≥5 | 25，43／92／106／144／164.4／196 | 29，49／95／112／156／173.4／216 | 29，49／95／112／156／173.4／216 |
| W3 首根即净子差 ≥5 | 24，43／85.25／112.5／145.25／164.8／196 | 29，49／95／112／156／173.4／216 | 29，49／95／112／156／173.4／216 |

分位依次为最小、p25、p50、p75、p90、最大。

## 验收与产物

| 项 | 状态 | 证据 |
| --- | --- | --- |
| A1 | 通过 | 两档各 24/24 块，各 288 局，共 576 局。全部 576 局的布局与先手、B 臂 192 局的结局与手数核对 C4a A10 封存记录一致。 |
| A2 | 通过 | 两档的逐臂界、三个配对界及布局族区间如上。 |
| A3 | 通过 | 逐臂报告 W1 的局数、根数和实选。C 在不亮旗和亮旗分别触发认证 9 次和 2 次。 |
| A4 | 不亮旗未通过，亮旗通过 | C 不亮旗全 W1 为 9/10、夺旗根 9/9。唯一漏选为耗尽末敌活动子的非夺旗胜着，已单列。亮旗全 W1 为 9/9。 |
| A5 | 通过 | C1 四条审计逐字节一致，SHA-256 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。 |
| A6 | 通过 | 旧 C2 审计 SHA-256 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`、P0-3b 审计 SHA-256 `a14d1b9a2d5154e21c842bb5b24d9c42c6c858e7b61ed7cc15a5bb9375f34281`，均逐字节一致。 |
| A7 | 通过 | 黄金日志 SHA-256 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。 |
| A8 | 通过 | `core/`、`observe/`、`belief/`、`strategy/`、`sim/`、`config/` 零差异。 |
| A9 | 通过 | [逐局 JSONL](../review_inputs/p0-3c-certified-paired.jsonl) 576 行、215,168 字节，SHA-256 `66f945edf4598faeabce6ff7d41242546ddbec6efeefc5e73fcc4e70b4bbc148`。 |
| A10 | 通过 | 全量 `tools/check.ps1` 退出 0，218.258 秒。包白名单通过，包 2,375,680 字节。 |
| A11 | 临时验证通过 | 以实际原生探针生成 2,216 字节的临时状态快照，`--check` 通过全部五组冻结值。仓库快照在合并后由主控刷新。 |
| A12 | 通过 | 不亮旗 749.000 秒、0.385 局/秒。亮旗 693.700 秒、0.415 局/秒。合计 1,442.700 秒、0.399 局/秒。峰值内存未测。 |
| A13 | 通过 | 删除清单见下。 |

对封存数据执行 `--summarize --reveal`，汇总 JSON 与工作 JSONL 均逐字节复现，无新增对局。提交的冻结 JSONL 沿用 CRLF，逐行等同于运行器的 LF 文件。对局耗时单独记录，未写入冻结档。

临时快照写入、校验分别耗时 119.660、116.471 秒。全量检查保留了本机编译环境的 `vswhere.exe` 查找提示。

对局逐个串行执行。本票只读取本机先验的聚合数据，评测留档限合成对局的结算与观测计数。没有联网或安装依赖。

## 未确认项

区间适用于这一批 24 个既有布局族和冻结 v3 搭档及敌手。其他布局、对手、搭档与真实 QQ 对局的结果均未验证。静步和局与进入窗口时点只记分母。本票提交及报告无需新增批准，合并和正式状态快照刷新由主控负责。

## 本次删除了什么

无。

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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.59048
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
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-f5a1542f-5082-40b2-a14c-fb371e457d28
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=2.17715
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-f5a1542f-5082-40b2-a14c-fb371e457d28\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-f5a1542f-5082-40b2-a14c-fb371e457d28\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=4.090883
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=D45EFDB45B32432149B53FC23D99F984EBD00AF0B7311AC50F7057F4A8DB4D87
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
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=1.591
integration_seconds=13.370
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2375680; hard limit=100000000; remaining=97624320
PASS dependency/include closure, file line budget, package whitelist; files=551 lines=66636 bytes=2375680
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.060s

OK
PASS task scope p0-3c-certified-paired-strength; changed paths=11
CHECK PASS elapsed_seconds=218.2583099
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

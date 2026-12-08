# T2a 冻结 v3 策略蒸馏

## 预登记

训练使用 P0-3c 的 24 个布局族（12062000–12062023）。验证使用 M1 的另 24 族（12062100–12062123）。两档规则均保留，合计计划再生 1,152 局，每局只以三个冻结 v3 席的实选为标签。无额外对局用于训练。每局按照封存的布局指纹、首席、规则档、被测席、策略、终局、手数和分席决策数核验，首次不一致即停止。迭代和晋升种子均与训练及验证范围隔离。只在本机保存脱敏的公开着法序列和对 v3 的逐局发送字节摘要。

按两档、冻结迭代 79 族、每族每臂四个轮换被测席比较 `flag-route-learned` 与 `flag-route-belief`。搭档和两敌席均为同一冻结 v3，先验沿用 T1。第 400 手截断仍为未知，报告胜／和／负／未知、有限差界与 95% 配对整块 bootstrap（6,000 次）。晋升面板使用 0 次。模仿指标只用于描述冻结验证族，结果不决定强度试验口径。

训练使用现有 C++ 策略塔与策略专用交叉熵更新。初始化种子 190250505，固定四遍，每遍学习率依次为 0.006、0.004、0.002、0.001。每遍重新按预定随机流打乱局序，完整遍末原子保存，推理冻结第四遍。模型不接收队分或残局最优动作标签。仅用标准库与已装 MSVC，没有科学库安装。

`JQPV0005` 沿用已有棋盘与动作编码。在 T1 公开域上添加目标初始槽位的相容军衔概率、M1 同一棋子六手内回返特征及亮旗规则位。训练与推理均调用同一原生编码。耗时较高且需额外假设的其它反事实效果不纳入此最小模型。

## 数据与信息边界

仲裁端在写入 v3 子进程前严格检查版本 1 的握手、当席决策帧及结束帧。握手只含静态棋盘、规则、席序和本席编号。当席帧由原生观察过滤产生，并再查每个非本席军衔是否为未知或已公开亮旗。事件序列只用已发生的公开碰撞结果、亮旗、退场和跳席。与写入管线相同的 JSON 序列化逐局计算 SHA-256，另存公开着法，未存任何外席私牌。教师关闭时钟选着，通过原生合法着回执核对选择。

两批 1,152 局的布局指纹、首席、终局、结算原因、总手数及分席决策数均与封存摘要逐局一致。仲裁端实际审核了 3,456 个握手、157,828 个决策消息和 3,456 个结束帧。

- 训练 24 个布局族、576 局、77,351 个 v3 标签。脱敏再生摘要 SHA-256 为 `9b60c5c89206cbc15716c3df72d7bc20f174e201eacc4b384323f522e9070fc9`。
- 验证 24 个布局族、576 局、80,477 个 v3 标签。脱敏再生摘要 SHA-256 为 `c7acb58a8cb546b5181d852abd7c6e59a241d5a3b0b8301446ba4c6b6a15c5ae`。

两批布局指纹不交叉，种子与迭代、晋升清单均不重合。训练从公开着法序列重放原生棋局，从每条标签的 v3 席投影本席观察与 T1 公共历史。裁判复算公开事件和原摘要后提供标签。终局和任一席隐藏身份没有参与交叉熵更新。

## 模型及边界验证

冻结第四遍权重，初始化种子 `190250505`。每遍摄入 77,351 个标签。MSVC `194033811`，训练器 SHA-256 `b122fdf61b6359b2c6a2bb0d8d1921771f49936ea5ac2699d332f5888e1dde04`。驱动采用标准库 Python `3.12.0`，可执行文件 SHA-256 `42ac541168e97dedb9aabd8be335539fc41c682e414b9e8d137b164fb68683b0`。无第三方依赖。同一锁定配方冷启动重训，四个检查点逐字节一致。

模型 `JQPV0005` 为 402,124 字节，SHA-256 `172873f72dc159ac75a149a5dc80b9f71134074f8957614820876de8b2777a65`，已登记到状态门禁。发布包白名单未纳入模型。[冻结模型](../review_inputs/t2a-model.bin) · [训练与检查点清单](../review_inputs/t2a-model-manifest.json)

以最终权重在两档各做 16 组敌方与搭档私牌替换。公开前缀、当席掩码、动作编码和同种子实选逐条一致。故意注入真实敌旗位置的阳性对照各 16／16 翻转实选。原生模拟与复盘均以日志指纹绑定先验和模型，缺模型及单字节篡改模型被拒绝。
对冻结的 181 个 W1 根，原护栏发出 181 次认证，学习策略实选 181 次可证终胜着。

## 实测

| 档 | 块数 | learned − belief 有限差界（pp） | 95% 配对区间（pp） |
| --- | ---: | ---: | ---: |
| 不亮旗 | 79/79 | [-8.39, -6.80] | [-13.77, -1.27] |
| 亮旗 | 79/79 | [-8.86, -7.59] | [-15.19, -1.58] |

不亮旗区间全为负。亮旗区间全为负。比较限定于同一约束下的冻结 v3 和迭代面板。晋升面板使用 0 次。

本轮蒸馏未达到锚点水平，也低于原 belief 基线。两档学习臂的和局数增加，同时胜局减少、负局增加。

| 档／策略 | 胜／和／负／截断 | 对 v3 得分有限界 | 被测席决策数 | 原生编码与选着 p50／p95（ms） | 含持续跟踪 p50／p95（ms） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 不亮旗／belief | 114／5／195／2 | [36.87%, 37.50%] | 13,357 | 0.015／0.027 | 0.243／0.347 |
| 不亮旗／learned | 82／20／211／3 | [29.11%, 30.06%] | 10,442 | 0.143／0.293 | 0.384／0.571 |
| 亮旗／belief | 103／6／207／0 | [33.54%, 33.54%] | 12,567 | 0.015／0.024 | 0.241／0.348 |
| 亮旗／learned | 64／28／220／4 | [24.68%, 25.95%] | 10,969 | 0.139／0.199 | 0.371／0.503 |

M1 留出集 80,477 个标签，top-1 为 21,534（26.76%），top-3 为 37,913（47.11%），平均负对数似然 2.8489。同分按合法着原始顺序，模仿统计与配对队分分开。

面板共 1,264 局，裁判侧检查 221,639 个决策的 12,739,647 个存活棋子域，排除真值 0 次。belief 逐局与 T1 冻结留档一致。

再生 3,201.949 秒（0.360 局/秒）。训练和编译 70.570 秒，四遍原生更新耗时分别为 16.3065／15.4808／15.5445／15.6547 秒。面板 3,496.353 秒（0.362 局/秒）。推理时延在裁判内围绕编码、推理、护栏及选着计时，另一列另计生产公开历史维护。
面板 Python 驱动累计峰值工作集 31.0 MiB。全进程树峰值未测。
训练时 C++ 训练器进程报告的累计峰值工作集为 6.8 MiB。

[逐局冻结件](../review_inputs/t2a-iteration.jsonl) SHA-256 `eeae74adacf5cc49e2b4e82a9754f45d17c3ae24dcaa2a231c266c37db2aff1c`。[区间复算、验证、时延与护栏汇总](../review_inputs/t2a-iteration-summary.json)

## 验收

| 项 | 状态 | 证据 |
| --- | --- | --- |
| A1 | 通过 | 实际 v3 出站协议严格校验，全部标签有对应的已审核本席决策。 |
| A2 | 通过 | 1,152/1,152 局逐项对账。 |
| A3 | 通过 | 布局族隔离，24＋24 族，两份评测种子清单零重叠。 |
| A4 | 通过 | 最终权重两档各 16/16，敌方及搭档隔离，阳性对照两档各 16/16。 |
| A5 | 通过 | 历史审计逐字节一致、黄金日志不变，禁改目录零差异。 |
| A6 | 通过 | 四遍训练种子、依赖版本、权重及 SHA-256 已冻结，`state.py --check` 通过。 |
| A7 | 通过 | 模仿、双档配对差和对 v3 的绝对得分见实测。 |
| A8 | 通过 | 被测席原生选择与含公开跟踪时延分列，均提供 p50／p95。 |
| A9 | 通过 | 全量 check 退出 0，见完整输出。 |
| A10 | 通过 | 产品代码变动 223 行新增、51 行删除，净增 172。修改文件均在 500 行内，新增函数均在 60 行内。既有 CLI main 入口原已超过 60 行，本轮仅接线参数与模型。 |

- `golden_seed42_sha256` 为 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。
- `c1_audit_sha256` 为 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。
- `c2_no_prior_audit_sha256` 为 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`。
- `p0_3b_certified_audit_sha256` 为 `a14d1b9a2d5154e21c842bb5b24d9c42c6c858e7b61ed7cc15a5bb9375f34281`。

## 本次删除了什么

删除 `PublicPrefix` 中重复维护公开碰撞及退场信号的代码，交给策略编码的共享记录函数。旧编码、历史模型入口、规则与冻结夹具保留。

## 未确认项与批准

只验证两个冻结规则档和指定锚点。全局棋力、未见搭档、真人队分及 QQ 兼容性未验证。未联网、未安装依赖，未执行训练外的晋升。合并及晋升面板由主控决定。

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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.85457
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
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-54f2ae5b-c61b-4834-8048-a4992aa79a1f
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=2.01048
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-54f2ae5b-c61b-4834-8048-a4992aa79a1f\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-54f2ae5b-c61b-4834-8048-a4992aa79a1f\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=4.0756726
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=EA9F712C1EB33690410B4A10C7F0E615D1AE894DDB39B82A3E97C4E164F251D3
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
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=1.707
integration_seconds=14.088
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2396160; hard limit=100000000; remaining=97603840
PASS dependency/include closure, file line budget, package whitelist; files=553 lines=66936 bytes=2396160
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.068s

OK
PASS task scope t2a-distill-v3; changed paths=25
CHECK PASS elapsed_seconds=255.5587108
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

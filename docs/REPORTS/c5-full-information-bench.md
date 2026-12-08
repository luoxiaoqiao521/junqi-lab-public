# C5 全明诊断与精确残局判定

分支 `codex/c5-full-information-bench`，基线 `db0177a`。

## 全明诊断

新增全明观察配置 `config/observation-full.json`。离线诊断程序直接用原生 `validate_observation` 读取它。现有 `junqi simulate-full` 仍从普通观察配置派生全明视角，两条入口共用观察过滤。亮旗配置依旧只公开触发后的军旗。

用原生全明入口复核种子 900000 的 `flag-route`，49 手日志重放通过，与诊断程序的该局决策数一致。

用不亮旗自对弈规则、生成布局种子 900000–900059，每个策略每档 60 局，四席同策略。全明与四暗使用同一开局及随机流。随机策略在两档局数、决策数、截断和来回挪子计数一致。研究先验文件不参与运行。前两项括号内分别为实选次数和唯一合法着次数。旗路回退分母只纳入存在路线的决策。

| 全明策略 | 决策／截断局 | 非工兵撞可见雷／百着（次／被迫） | 可见必败／百着（次／被迫） | 旗路回退 | 无目的着 | 六手内回原格 | 已知碰撞评分 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| random | 43,148／4 | 0.6814（294／0） | 3.9492（1,704／2） | 5.50%（1,433／26,068） | 48.35%（20,862） | 3.91%（1,687） | 0 |
| flag-route | 5,481／0 | 0.2189（12／0） | 0.0000（0／0） | 3.94%（76／1,928） | 20.31%（1,113） | 0.78%（43） | 21,445 |
| flag-route-evidence | 5,481／0 | 0.2189（12／0） | 0.0000（0／0） | 3.94%（76／1,928） | 20.31%（1,113） | 0.78%（43） | 21,445 |

| 四暗策略 | 决策／截断局 | 非工兵撞可见雷／百着 | 可见必败／百着 | 旗路回退 | 无目的着 | 六手内回原格 | 已知碰撞评分 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| random | 43,148／4 | 0（0／0） | 0（0／0） | 未定义（0 个可行计划） | 73.37%（31,656） | 3.91%（1,687） | 0 |
| flag-route | 17,877／0 | 0（0／0） | 0（0／0） | 未定义（0 个可行计划） | 67.24%（12,020） | 19.81%（3,542） | 0 |
| flag-route-evidence | 17,644／0 | 0（0／0） | 0（0／0） | 未定义（0 个可行计划） | 65.51%（11,558） | 13.91%（2,455） | 0 |

全明的五个行为指标中，两条旗路策略均低于随机对照。四暗两条旗路策略的六手内回原格比例高于随机，分别为 19.81% 和 13.91%，随机为 3.91%。四暗的可见接触计数为零，无目的判据也只覆盖当前观察能识别的旗与威胁。

每次量旗路时固定其他占位，只允许中间静步和末步取旗。用原生步法生成最少合法走法跳数，工兵可转弯，普通子按其铁路限制。每面可见敌旗单独计算，最近值用于回退率。旗离场表示该目标结束。威胁格集合由当下可合法接触且能移除可见目标的落点组成。无目的判据另外比较本方受威胁旗数及其他棋子是否得到新铁路通路。来回挪子按裁判棋子 ID 与此前六手的离格记录识别，不把身份交给棋手。

已知碰撞计数只覆盖实际进入选着评分回调的候选，跳过当手终局旗分等提前返回。随机仍走既有随机入口。补充跑了每档各 3 局 `heuristic-2-all`、`heuristic-3-all`，两者各记录全明 1,534 次、四暗 0 次。此前已有全明的 960 格碰撞语义夹具，本票新增整局计数和同口径四暗对照。见 [碰撞语义回执](heuristic-collision-semantics.md)。

### 三个实测复盘现象

1. **炸弹触碰可见雷。** C5b 按攻击方军衔复核，两条旗路策略各有 109 次工兵排雷、12 次炸弹换雷、0 次普通子撞雷。炸弹换雷在该配置下同消，单列为资源取舍。可复核局面为种子 900001、走前 ply 94、席 0、114→113。
2. **旗路回退。** 两条旗路策略各有 76／1,928 次计划回退，上述局面旗路从 2 跳升到 3 跳。精确残局 `1-0` 和 `1-3` 中，两条策略均把当前必胜走成必负。
3. **无目的着。** 两条旗路策略各有 1,113／5,481 着同时满足五个无目的判据。可复核局面为种子 900000、走前 ply 19、席 1、47→42。

## 精确残局

C5 的判定器在 ≤6 个存活棋子（含旗）的合成局面求团队 WDL，C5b 已移到 `sim/review_endgame.h` 共用。Alpha-beta 按实际下一席的队伍选择极值，跳席时沿用原生裁判结果。置换表的键含占位与军衔、行动席、对局类别、退场和亮旗标志、绝对手数和静步计数。键相等另做结构比较。原生静步上限必须为正，每次碰撞至少减少一个子，故搜索有限。超预算或裁判截断会报未判定。合成短钟面板使用 2–4 手静步上限和原生「无合法着退场」规则分支，70 手自对弈规则用独立合成夹具验证。

胜局距离计算面对最长抵抗的最短强制胜手数。负局按同一对抗原则计算，和局取双方沿保和着法可走到终局的最短手数。最优着集合同时满足博弈值及这个距离口径。逐候选的博弈值用于单独判断保值。搜索与测试复用 `legal_moves`、`step`、`resolve`。

| 正确性夹具 | 结果 |
| --- | --- |
| 已知答案 | 胜 1 手、负 2 手、和 1 手。70 手规则余一静步时，立即夺旗答案相同。 |
| 置换表开启与关闭 | 三个合成局面逐候选 WDL、根值、距离及最优着集合一致。关闭时分配 0 字节。 |
| 正序与逆序 | 相同三局面的逐候选 WDL、根值、距离及最优着集合一致。正常顺序置换表实际命中 1,724 次。 |
| 拒绝条件 | 七子输入拒绝。超一节点预算报未判定。 |

### 静态着法对照

6 组预定几何各轮换四席，共 24 根，其中 12 根有四个活动席。结果按行动方为 8 胜、16 和、0 负。分数符号指现有 `MoveScore.total()` 的正、零、负，主口径与所选着之后的精确值配对。败局根在独立已知答案夹具覆盖。

| 策略 | 保博弈值 | 必胜转非胜 | 保胜着手数增量 | 评分符号与实选着值 | 补充对照，全部候选评分符号与着值 |
| --- | ---: | ---: | ---: | ---: | ---: |
| flag-route | 22／24 | 2／8 | 0 手（6 个保胜样本） | 6／24 | 40／436 |
| flag-route-evidence | 22／24 | 2／8 | 0 手（6 个保胜样本） | 6／24 | 40／436 |

`1-0` 实选 52→51，`1-3` 实选 22→21。两根的最短强制胜都是 3 手，实选均转为必负。保胜样本的距离增量与这两例分开报告。

和局要求整数偏好分恰好为零才记作符号一致，面板中的 16 个和局对这项指标影响较大。6／24 与 40／436 是上述判据下的一致率，不能用来推断评分与博弈值反相关。

### 孤子围捕子数

单一攻击席先行、孤立守子独占另一席，静步钟为 3，盘面无军旗。目标是使原生裁判移除守子，含碰撞与无合法着退场。固定守子位置，表值是存在强制捕获见证的最小攻击子数。

| 守子所在区域（节点） | 工兵 | 排长 | 司令 |
| --- | ---: | ---: | ---: |
| 铁路（32） | 1 | 1 | 1 |
| 普通道路（55） | 1 | 1 | 1 |
| 行营邻接路点（37） | 1 | 1 | 1 |
| 中心行营（42） | 4 | 4 | 4 |

道路及铁路三行都有一个攻击子的原生搜索见证。中心行营有四个相邻保护营。至多三个攻击子时，守子能在第一手走进一个空营，且该营至少有一条合法普通出口，第三手前无法被吃或困死。这个下界由原生入格和棋盘邻接验证。四子上界由判定器求出，攻方炸弹、旅长、军长、司令依次位于 31、38、46、48，首着 31→36，之后可强制移除三种测试守子中的任一种。

另加「开局禁止合法接触」时，普通道路仍有一子见证。铁路和行营邻接各穷举一个攻击子，三种守子分别各查 1,026 和 1,160 个有效局面，均未发现一子能强制捕获。两子只查目标附近 12 个点的指定攻击军衔，未找到见证。铁路三行各 61 个两子局面完成，行营邻接三行含 14、15、22 个节点预算未判定。两处的最小 k 仍未确认，已证下界为 2。四个指定点、三个守子等级、先行席及静步钟以外未测。

## 一对一子力单元测试

`MatchKind::SouthNorth` 下 6 个合成接触通过，覆盖工兵排雷、非工兵撞雷、炸弹兑司令、同阶互毁、高阶吃低阶及逆阶损失。两种旗路策略的物质评分项分别与对应的原生碰撞结果核对。另跑原生 `simulate-single` 后复算 180 手日志。

1. 一对一**没有搭档**，协同打法完全测不到；用户的主线目标是协同，不能用一对一代替。
2. 一对一**没有席序**。「下一个行动的敌席能否反吃」是四席里决定性的项，一对一结构上无法表示。
   因此**绝不能用一对一的结果调权重**，否则会系统性低估恰好最重要的那一项。

## 验收、范围与产物

| 项 | 结果 | 证据 |
| --- | --- | --- |
| A1 全明配置 | 通过 | 原生解析、敌方与搭档军衔、亮旗对照。 |
| A2 四暗审计 | 通过 | 四条与 C1 逐字节相同，SHA-256 为 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。 |
| A3 黄金日志 | 通过 | `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。 |
| A4 全明诊断 | 通过 | 三个策略各 60 局，六项均实测，JSONL 见下。 |
| A5 已知碰撞评分 | 通过 | 两个旗路策略各为全明 21,445、四暗 0。 |
| A6 判定器正确性 | 通过 | 三组正确性对照及拒绝条件。 |
| A7 判定器指标 | 通过 | 两策略同一 24 根，三项均实测。 |
| A8 最小围捕子数 | 通过 | 四个指定点、三个军衔，另列禁止开局接触时未判明的条件。 |
| A9 一对一 | 通过 | 六个单元用例、原生模拟与重放、两条局限。 |
| A10 保护路径 | 通过 | `strategy/`、`belief/`、`core/`、`observe/`、`sim/` 零改动。 |
| A11 全量检查 | 通过 | 退出 0，耗时 190.345 秒。白名单包 2,329,724 字节，诊断程序与全明配置均未入包。完整输出附后。 |
| A12 耗时与内存 | 通过 | 面板 24 根、109,056 次节点访问，求解 p50／p95 为 352.9／12,090.2 μs，置换表峰值分配 106,608 字节。 |
| A13 工程预算 | 通过 | 新增 10 行配置与净增 13 行构建脚本，发布程序零改动。新增测试文件最长 259 行，逐个核对新增函数均不超过 60 行。 |
| A14 删除及边界 | 通过 | 见下。 |

### 本次删除了什么

没有删除代码或文件。全明和一对一结果只作诊断，晋升仍用四暗配对冻结 v3。没有调权重、另建棋手或加入全明策略分支。判定器仅支持六子以内，未发布，也未接入选着。全明未使用信念权重，`belief/` 未改。

本地运行结果在 `build/c5/`，诊断可执行文件由 `tools/build.ps1` 构建。全明档三种策略共 180 局，耗时约 14.99 秒，约 12.0 局／秒。四暗档共 180 局，耗时约 32.43 秒，约 5.55 局／秒。整局诊断进程的峰值内存未测。其余规则、位置及军衔组合未外推。

最终编译产物的 24 根求解面板耗时 0.100 秒，约 240 根／秒，分位数按最近秩记录。置换表峰值包含桶和条目的实际分配，非进程工作集。围捕尝试 7,899 个合成局面，7,848 个得出结果，51 个超节点预算，整扫耗时 12.131 秒。实际浏览器视觉、QQ 兼容和独立拓扑仍待核实。本轮无需追加批准。

`git diff --stat` 的配置、构建与测试部分如下。

```text
 config/observation-full.json             |  10 ++
 tests/full_information_bench.cpp         | 190 +++++++++++++++++++++++
 tests/full_information_endgame_bench.cpp | 259 +++++++++++++++++++++++++++++++
 tests/full_information_fixtures.h        | 192 ++++++++++++++++++++++++
 tests/full_information_metrics.h         | 140 +++++++++++++++++
 tests/full_information_solver.h          | 242 +++++++++++++++++++++++++++++
 tools/build.ps1                          |  14 +-
 7 files changed, 1046 insertions(+), 1 deletion(-)
```

### 三份全明 JSONL（LF）

复算命令为 `build/full_information_bench.exe config/ruleset-selfplay.json config/observation-full.json POLICY 60`。四暗对照将观察配置换成 `config/observation.json`。留档将 Windows stdout 行尾统一为单个 LF 再计算 SHA-256。

| 文件 | SHA-256 |
| --- | --- |
| `docs/review_inputs/c5-fullinfo-random.jsonl` | `1e3f411b85bc017857f381504b5ce27410f140605e8b20d438b3266baa43ac20` |
| `docs/review_inputs/c5-fullinfo-flag-route.jsonl` | `6a17fee7efe01caea4b89ed0f7bdc7aa11fce950b27cce06853bcfe9eb6d16a7` |
| `docs/review_inputs/c5-fullinfo-flag-route-evidence.jsonl` | `7754f20b333c0707b299a2d2a9537059b994507aef33c06ac4b2e9d9016253a7` |

```json
{"policy":"random","visibility":"full","first_seed":900000,"games":60,"truncated":4,"decisions":43148,"visible_mine_hits_per_100":0.68137573,"visible_mine_hits":294,"forced_mine_hits":0,"visible_certain_loss_per_100":3.949198109,"visible_certain_losses":1704,"forced_certain_losses":2,"flag_distance_regression_rate":0.05497161271,"flag_plan_decisions":26068,"flag_distance_regressions":1433,"purposeless_move_rate":0.4834986558,"purposeless_moves":20862,"shuffle_rate":0.03909798832,"shuffle_moves":1687,"known_collision_branch_hits":0,"selected_known_contacts":3669,"examples":{"unreachable":130,"mine":{"seed":900001,"ply":187,"seat":3,"from":16,"to":21,"before":0,"after":0},"loss":{"seed":900000,"ply":6,"seat":0,"from":127,"to":90,"before":0,"after":0},"regression":{"seed":900000,"ply":167,"seat":1,"from":4,"to":60,"before":6,"after":7},"purposeless":{"seed":900000,"ply":0,"seat":2,"from":75,"to":76,"before":0,"after":0},"shuffle":{"seed":900000,"ply":21,"seat":3,"from":106,"to":111,"before":0,"after":0}}}
{"policy":"flag-route","visibility":"full","first_seed":900000,"games":60,"truncated":0,"decisions":5481,"visible_mine_hits_per_100":0.21893815,"visible_mine_hits":12,"forced_mine_hits":0,"visible_certain_loss_per_100":0,"visible_certain_losses":0,"forced_certain_losses":0,"flag_distance_regression_rate":0.03941908714,"flag_plan_decisions":1928,"flag_distance_regressions":76,"purposeless_move_rate":0.2030651341,"purposeless_moves":1113,"shuffle_rate":0.007845283707,"shuffle_moves":43,"known_collision_branch_hits":21445,"selected_known_contacts":2915,"examples":{"unreachable":130,"mine":{"seed":900001,"ply":94,"seat":0,"from":114,"to":113,"before":0,"after":0},"loss":null,"regression":{"seed":900001,"ply":94,"seat":0,"from":114,"to":113,"before":2,"after":3},"purposeless":{"seed":900000,"ply":19,"seat":1,"from":47,"to":42,"before":0,"after":0},"shuffle":{"seed":900008,"ply":82,"seat":3,"from":79,"to":64,"before":0,"after":0}}}
{"policy":"flag-route-evidence","visibility":"full","first_seed":900000,"games":60,"truncated":0,"decisions":5481,"visible_mine_hits_per_100":0.21893815,"visible_mine_hits":12,"forced_mine_hits":0,"visible_certain_loss_per_100":0,"visible_certain_losses":0,"forced_certain_losses":0,"flag_distance_regression_rate":0.03941908714,"flag_plan_decisions":1928,"flag_distance_regressions":76,"purposeless_move_rate":0.2030651341,"purposeless_moves":1113,"shuffle_rate":0.007845283707,"shuffle_moves":43,"known_collision_branch_hits":21445,"selected_known_contacts":2915,"examples":{"unreachable":130,"mine":{"seed":900001,"ply":94,"seat":0,"from":114,"to":113,"before":0,"after":0},"loss":null,"regression":{"seed":900001,"ply":94,"seat":0,"from":114,"to":113,"before":2,"after":3},"purposeless":{"seed":900000,"ply":19,"seat":1,"from":47,"to":42,"before":0,"after":0},"shuffle":{"seed":900008,"ply":82,"seat":3,"from":79,"to":64,"before":0,"after":0}}}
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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.39043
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
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-0bd12e25-c229-4c65-a42d-50d4ebd2e0ae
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.84592
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-0bd12e25-c229-4c65-a42d-50d4ebd2e0ae\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-0bd12e25-c229-4c65-a42d-50d4ebd2e0ae\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.7468022
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=0B67DE77270734602DCA166A6725E57BC33C3FD04389F3A13124A1441FC014E1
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
integration_seconds=8.465
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2329724; hard limit=100000000; remaining=97670276
PASS dependency/include closure, file line budget, package whitelist; files=547 lines=65562 bytes=2329724
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.067s

OK
PASS task scope c5-full-information-bench; changed paths=18
CHECK PASS elapsed_seconds=190.3448118
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

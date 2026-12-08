# C3 人谱布局先验校准

分支 `codex/c3-human-layout-prior`，运行基线 `5eadbc9`。

## 数据卫生和分母

| 步骤 | 数量 |
| --- | ---: |
| 纳入枚举的输入文件 | 3,525 |
| A 级，按原生档案规则唯一方向完整重演 | 3,349 |
| B 级，已核对部分未发现矛盾 | 30 |
| C 级，结构失败 | 146 |
| C 级中四家布局结构失败／事件长度失败 | 124／22 |
| 成功解码后的额外原生校验失败 | 0 |
| 按布局与事件内容去重排除的重复 | 60 |
| 去重后精确整桌布局集，按四席相对坐标与镜像分组后的整桌族 | 3,319／3,319 |
| 整桌内单席布局出现次数 | 13,276 |
| 唯一单席镜像模板族 | 10,995 |

每份通过原生结构检查的谱，四席按 `layout_slot_node` 映射至非行营的相对槽位。精确内容哈希复用原解码器。四席标签重排、镜像属于去重与防泄漏分组。统计使用实际观察到的原始左右方向，镜像分组不生成额外样本。B 级证据只支持原生校验范围内「未发现矛盾」；布局标签已另由核心校验。

来源和整桌族连通分量如下。任何一折只以其中一个分量为确认，其余八组是开发候选。

| 分量 | 仅含不透明桶号 | 整桌族 |
| --- | --- | ---: |
| 1 | src-01、src-09、src-13 | 1,619 |
| 2 | src-02、src-03、src-06 | 824 |
| 3 | src-04 | 51 |
| 4 | src-05 | 151 |
| 5 | src-07 | 128 |
| 6 | src-08 | 156 |
| 7 | src-10 | 177 |
| 8 | src-11 | 200 |
| 9 | src-12 | 13 |

每个外折在八个开发分量里再次逐个留一选参，先按开局对数损失选 Dirichlet 强度，再在选定强度下按检索对数损失选收缩强度。两步各试 4 个值，相容判据固定为原生硬层。每个内验证分量的检索选参至多随机取 64 个合法单席，种子固定。外折训练书逐折清除与该留出分量重复的单席镜像族。全库精确方向相同的单席只确认一次，归给含该模板的最小分量，同规模以分量编号裁定。用于逐折防泄漏的名单仍覆盖原分量全部模板。

## 校准方法

- 开局边际以原生 `compatible_rank_mask` 为支持集，同时比较支持内均匀先验与 C2 的 `rank_stock(...).on_board.maximum - 已见同军衔数量`。平滑强度候选为 1、8、64、512，检索收缩强度候选为 1、8、32、128。两步分别把 C2 存量概率和边际概率按对应强度加入伪计数。
- 检索以固定且独立于标签的两个槽位顺序模拟开局暴露，取 (k=0,1,3,5,8,12,16,20)。原生 Hall 收紧先处理公开身份，随后按该敌方单席所有槽位的掩码交集筛查完整布局。空检索回退边际，有匹配时按书内匹配数和收缩强度加权。表中的「小检索」指匹配数正且小于该折的收缩强度。这里的槽位暴露是受控测量，实战的暴露顺序仍待独立检验。
- 各外折分别计算自然对数损失差 (d_k=mathrm{NLL}_{人谱}-mathrm{NLL}_{C2})。主口径每个分量等权，次要口径按预测条数加权。以 (B=9) 个分量为单位固定种子重采样 6,000 次，取百分位区间。9 块限制区间分辨率，折间训练书重叠使独立性只是近似。
- 左右偏好按座位相对坐标估计。预先比对司令在右半与左半的经验频率差，并以原生镜像映射核查全部军衔与对称槽的差，用分量重采样给出同时误差带。公开表格只含聚合概率和计数。

## 九折结果

| 留出分量 | 开发书单席 | 确认单席 | 移除开发重叠 | 确认重复归别折 | 平滑／收缩 | 配对 NLL 差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 5,621 | 5,342 | 49 | 47 | 8／32 | −0.300096 |
| 2 | 8,438 | 2,530 | 70 | 41 | 8／32 | −0.337045 |
| 3 | 10,810 | 202 | 39 | 0 | 8／32 | −0.343200 |
| 4 | 10,424 | 552 | 53 | 34 | 8／32 | −0.354743 |
| 5 | 10,513 | 494 | 33 | 4 | 8／32 | −0.339623 |
| 6 | 10,412 | 594 | 8 | 6 | 8／32 | −0.334484 |
| 7 | 10,528 | 484 | 9 | 0 | 8／32 | −0.319365 |
| 8 | 10,242 | 767 | 5 | 2 | 8／32 | −0.318381 |
| 9 | 10,965 | 47 | 0 | 0 | 8／32 | −0.332837 |

等权平均 NLL 差为 **−0.331086**，按 **B=9** 个分量重采样的 95% 区间为 **[−0.340800, −0.320692]**。按 275,300 个预测条数加权为 **−0.318003**。两种口径方向一致。九折选参均为平滑 8、收缩 32。

11,012 个方向保留的唯一单席共贡献 275,300 个开局预测。镜像分组的有效模板族分母为 10,995，方向不同的实际模板分别贡献统计。

| 开局先验 | 单槽 NLL | 多类 Brier | Top-1 |
| --- | ---: | ---: | ---: |
| 布阵支持内均匀 | 2.326598 | 0.902020 | 25.111% |
| C2 存量加权 | 2.276591 | 0.892279 | 20.440% |
| 人谱边际 | 1.958588 | 0.817401 | 28.878% |

### 人谱边际分箱校准曲线

只对硬层相容军衔的预测分箱。表内横坐标为箱内预测均值，纵坐标为经验频率。空箱不连线。

| 预测箱 | 条数 | 平均预测 | 经验频率 |
| --- | ---: | ---: | ---: |
| [0.0, 0.1) | 1,784,039 | 0.047123 | 0.047917 |
| [0.1, 0.2) | 770,745 | 0.135464 | 0.134277 |
| [0.2, 0.3) | 150,411 | 0.232143 | 0.233002 |
| [0.3, 0.4) | 69,829 | 0.353536 | 0.346590 |
| [0.4, 0.5) | 33,036 | 0.436248 | 0.430984 |
| [0.5, 0.6) | 11,012 | 0.536722 | 0.551217 |
| [0.6, 0.7) | 11,012 | 0.626253 | 0.614421 |
| [0.7, 0.8)、[0.8, 0.9)、[0.9, 1.0] | 各 0 | — | — |

### 已暴露子数与相容检索

NLL 两列按预测条数汇总。分差与区间按九个分量等权。每个正暴露档均运行 22,024 次查询，收缩强度均为 32。

| 已暴露子数 | 未见槽位预测数 | 边际 NLL | 检索 NLL | 配对差 | 95% 区间 | 空集回退 | 非空中小检索 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 275,300 | 1.958588 | 1.958588 | 0 | [0, 0] | — | — |
| 1 | 528,576 | 1.964144 | 1.950076 | −0.015124 | [−0.016752, −0.013777] | 0.041% | 0.309% |
| 3 | 484,528 | 1.951198 | 1.927640 | −0.029229 | [−0.033265, −0.024974] | 1.902% | 43.471% |
| 5 | 440,480 | 1.976660 | 1.962320 | −0.018108 | [−0.021030, −0.015127] | 30.349% | 95.267% |
| 8 | 374,408 | 1.930240 | 1.928082 | −0.002714 | [−0.004089, −0.001665] | 94.560% | 100.000% |
| 12 | 286,312 | 1.861246 | 1.860711 | −0.000811 | [−0.001432, −0.000379] | 99.619% | 100.000% |
| 16 | 198,216 | 1.606602 | 1.606482 | −0.000173 | [−0.000373, −0.000036] | 99.868% | 100.000% |
| 20 | 110,120 | 1.170561 | 1.170549 | −0.000017 | [−0.000039, −0.000002] | 99.955% | 100.000% |

检索收益在暴露 3 子时最大。暴露 12 至 20 子时几乎都回退，等权降损每槽小于 0.001。已测正暴露档的差值仍为负，因此没有观测到收益严格归零的一段。

### 左右对称待检假设

司令右半相对左半的频率差为 −1.009 个百分点，95% 分量区间 [−4.074, +2.273] 个百分点，跨零。军衔与镜像槽的最大绝对差为军旗在相对槽 23 对 21 的 +7.375 个百分点，同时误差带半宽 8.815 个百分点。0 个槽位差超出该带。现有分量不足以判定左右对称，先验继续保留方向。

## 验收和数据边界

| 项 | 结果 | 核对 |
| --- | --- | --- |
| A1 分级 | 通过 | 3,525 份均入分母，A/B/C 与失败原因已列。 |
| A2 样本卫生 | 通过 | 内容、整桌、单席分别去重，九个来源和布局分量及逐折剔除已列。 |
| A3 支持与严格正值 | 通过 | 合成正反例拒绝给掩码外配质量或把可行军衔置零。确认中的开局与检索逐项通过同一断言。 |
| A4 边际校准 | 通过 | 单槽 NLL、Brier、Top-1 和分箱曲线已列。 |
| A5 C2 比较 | 通过 | 九个外折均为负，宏平均区间全为负。 |
| A6 检索 | 通过 | 逐暴露档报告两层 NLL、配对差、回退和小检索收缩。 |
| A7 选参隔离 | 通过 | 每折 8 次内留出，4 个平滑与 4 个收缩候选，1 种相容判据，每个外折只计分一次。 |
| A8 棋手接入边界 | 通过 | `strategy/`、`sim/` 差异为空，C3 查询符号搜索无匹配。 |
| A9 数据边界 | 通过 | 本地派生目录、白名单与 Git 状态已核对。 |
| A10 全量检查 | 通过 | `check.ps1` 退出 0，耗时 178.777 秒。 |
| A11 时延和体积 | 通过 | 154,168 次查询，过滤和未知槽分布的 p50 232.0 μs、p95 704.8 μs。 |
| A12 删除清单 | 通过 | 见下。 |

- 本机衍生物位于 `data/derived/c3-human-layout-prior/`。`book.bin` 每条仅由 25 个相对槽的军衔字节组成，无附带字段。`marginal.json` 包含槽位军衔计数及平滑、收缩强度。`hygiene.json`、`fold-*-aggregate.json`、`calibration.json` 只有不透明桶号、分量号、槽位／军衔索引及聚合指标，外折开启标记为空文件。人谱内容与原路径只在本机读取和内存中处理。
- 标准检查刷新并确认发布包 12 项白名单逐项相同，包为 **2,320,508 字节**。`dist/` 不含衍生目录或检索书，Git 没跟踪这两个目录。检索书单独存放，11,012 条、275,300 字节。
- 样本卫生 209.245 秒，约 16.85 份/秒。嵌套选参与外折确认合计 181.227 秒，进程峰值工作集 44,507,136 字节。检索计时从硬掩码已生成后开始。
- 全量九分量书采用稳定的 8／32。该书没有独立留出验证，质量只能由上述折内建书的交叉验证估计。档案规则与目标平台兼容性仍待验证。当前工作无需新增批准。

### 本次删除了什么

没有删除仓库文件。重复和跨折重叠的模板只从对应统计或开发书中移除。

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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.44878
C2 evidence fixtures ruleset-selfplay.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
C2 evidence fixtures ruleset-selfplay-reveal.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-d16a9db4-1a33-4fd1-9fc2-a1fd2e8604a2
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.846
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-d16a9db4-1a33-4fd1-9fc2-a1fd2e8604a2\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-d16a9db4-1a33-4fd1-9fc2-a1fd2e8604a2\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.670434
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=D6DFC6B01111331F676CC09E9F44A5DCD52DD28FDE33D6B1F014D434E065DC54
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
integration_seconds=8.740
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2320508; hard limit=100000000; remaining=97679492
PASS dependency/include closure, file line budget, package whitelist; files=545 lines=65416 bytes=2320508
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.066s

OK
warning: in the working copy of 'ops/task.json', LF will be replaced by CRLF the next time Git touches it
PASS task scope c3-human-layout-prior; changed paths=13
CHECK PASS elapsed_seconds=178.7770537
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

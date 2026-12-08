# P0-3 优势窗口与终局兑现

分支 `codex/p0-3-conversion-diagnostics`。轨迹基线 `6bf61a0`，裁定 `c67223d`。不亮旗四暗自对弈，两组各 60 局，四席分别使用同一策略。策略只用于识别冻结轨迹；这批对局用于机制诊断。两臂的每个种子都配对核验了四席布局和首手。

## 口径和实现

- 每档窗口按全局走前顺序单独锁定首根 `t*` 和行动队 `T*`。判定输入为当席观察、公共退场、规则和截至该根的硬相容掩码。后续公开碰撞和终局用于算兑现结果与中途事件。无窗局保留在 60 局分母里。静步自然和计 0.5；截断留在命中分母，设已结得分和为 A，未知数为 U，得分率界为 `[A/n, (A+U)/n]`。 [票书](../TICKET_P0_3.md) · [评测合同](../EVAL_PLAN.md#3-得分截断与不确定性)
- W1 枚举原生合法着，区分最后敌旗优先终胜和双方最后可动子同消。W2a 在诊断侧投影已证拔席、行动席耗尽、实际席序和终局守卫，所有相容碰撞分支均清楚才认证。W2b 采用已定真旗的两跳以内冻结障碍通路及邻接道路无相容雷。W2 主行含 W1 同根，另列去掉 W1 同根的 W2。相容旗放宽行允许单值旗和非单值旗参与，另列仅非单值旗的对照。
- W3 只使用行动队公开二打一。局数与终局按 W3 首根的净子差分层。根数按各根当时净子差分层，因此同一局后续可以跨层。剩余手数为终局手数减走前 `t*`，包含触发根将执行的走法。窗口后机制从触发着后的下一着计到终局着之前。每局最小子数包括终局清盘帧，残局根数仅统计实际有决策的走前根。
- 原生诊断调用正式 replay 校验逐帧日志，再以公开输入计算窗口。Python 验证面板并汇总。公开示例只保存走前手号及公共占位、公开亮旗、轮次、静步钟、退场和规则的哈希。 [诊断入口](../../tests/p0_3_conversion.cpp) · [窗口判定](../../tests/p0_3_windows.h) · [锁定与终局记账](../../tests/p0_3_ledger.h) · [聚合脚本](../../tests/p0_3_conversion.py) · [汇总 JSON](../review_inputs/p0-3-conversion-diagnostics.json)

## 结果

两臂各有 6 局出现 W1，最终各 1 胜、5 和。实际走到 W1 时，旧旗路选中可证终胜着 1／295 次，证据旗路 1／181 次。重复命中根可能出自同一局，所以兑现的局级分母仍各为 6。W2 在旧旗路命中 16 局，最终 1 胜、14 和、1 负；证据旗路命中 10 局，全部自然和。W3 命中后两臂均无反胜负，和局分别占 21／30 与 19／21。

全 35,521 个根中，≤15 子为 0，≤20 子仅 23。首次 W3 的在场子数中位数为 31／33，静步和终局仍为 29／40。这批轨迹的终局大量发生在六子判定器覆盖之外。旧旗路和证据旗路各有 51／58 局静步和，140 手内真胜为 1／0 局。该结果只描述冻结自对弈面板。

### 表 1　100／140 手与终局概况

| 指标 | flag-route | flag-route-evidence |
| --- | --- | --- |
| 局数 | 60 | 60 |
| 自然终局（胜负／和） | 60（9／51） | 60（2／58） |
| 截断 | 0 | 0 |
| 总手数 | 17877 | 17644 |
| 手数（均值／p50／p90／最大） | 297.95／301／375.2／421 | 294.07／295／352／461 |
| 100 手内胜负／和／未自然结算 | 0／0／60 | 0／0／60 |
| 140 手内胜负／和／未自然结算 | 1／0／59 | 0／0／60 |
| 首个退场（局数／发生手号 p50） | 30／175.5 | 21／206 |
| W1 根实选终胜着／漏选 | 1／294 | 1／180 |
| ≤6 子公开单值根／精确 Win 根 | 0／0 | 0／0 |

#### C4a 跨面板背景

C4a 只读既有逐局摘要，缺少逐手日志，主表分母保持 120 局。亮旗 A00／A01 各有 3 局总截断，其中 2 局达到 400 手，另 1 局在 211 手因无合法着截断。每臂 96 局。 [C4a 回执](c4a-prior-and-cost.md)

| 规则与实验臂 | 100 手内胜负／和 | 140 手内胜负／和 | 400 手截断／全部截断 |
| --- | --- | --- | --- |
| dark A00 | 4／0 | 24／0 | 0／0 |
| dark A01 | 4／0 | 24／0 | 0／0 |
| dark A10 | 2／0 | 18／0 | 1／1 |
| dark A11 | 2／0 | 18／0 | 1／1 |
| reveal A00 | 2／0 | 17／0 | 2／3 |
| reveal A01 | 2／0 | 17／0 | 2／3 |
| reveal A10 | 3／0 | 26／0 | 0／0 |
| reveal A11 | 3／0 | 26／0 | 0／0 |

### 表 2　窗口命中、终局兑现与剩余手数

| 窗口 | 策略 | 命中局／总局 | 命中根 | 胜／和／反胜负／截断 | 得分率界 | 剩余手数（最小／p25／p50／均值／p75／p90／最大） | ≤100／≤140 真胜 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| W1 | flag-route | 6／60 | 295 | 1／5／0／0 | [58.33%, 58.33%] | 68／70／90／98.5／119／136.5／151 | 0／0 |
| W1 | flag-route-evidence | 6／60 | 181 | 1／5／0／0 | [58.33%, 58.33%] | 16／66.75／69／64.33／69.75／83／96 | 0／0 |
| W2（含 W1 同根） | flag-route | 16／60 | 840 | 1／14／1／0 | [50.00%, 50.00%] | 69／121.75／156.5／162.69／186.25／241／265 | 0／0 |
| W2（含 W1 同根） | flag-route-evidence | 10／60 | 348 | 0／10／0／0 | [50.00%, 50.00%] | 69／108.5／129.5／128.9／148.75／171.4／184 | 0／0 |
| W2a（拔席） | flag-route | 13／60 | 400 | 1／11／1／0 | [50.00%, 50.00%] | 89／124／153／155.38／176／189.4／253 | 0／0 |
| W2a（拔席） | flag-route-evidence | 8／60 | 161 | 0／8／0／0 | [50.00%, 50.00%] | 69／95.75／112／116.88／133.75／156.7／184 | 0／0 |
| W2b（定旗短路） | flag-route | 10／60 | 692 | 1／8／1／0 | [50.00%, 50.00%] | 69／123.75／175.5／173.8／218.5／259.6／265 | 0／0 |
| W2b（定旗短路） | flag-route-evidence | 6／60 | 273 | 0／6／0／0 | [50.00%, 50.00%] | 90／110.25／126／128／144.75／160／170 | 0／0 |
| W2（去 W1 同根） | flag-route | 15／60 | 794 | 1／13／1／0 | [50.00%, 50.00%] | 99／134.5／160／168.93／192.5／244.6／265 | 0／0 |
| W2（去 W1 同根） | flag-route-evidence | 10／60 | 301 | 0／10／0／0 | [50.00%, 50.00%] | 69／108.5／129.5／128.9／148.75／171.4／184 | 0／0 |
| 相容旗（非认证，含单值） | flag-route | 40／60 | 2929 | 2／33／5／0 | [46.25%, 46.25%] | 6／133／174／178.32／229.25／269.4／334 | 0／1 |
| 相容旗（非认证，含单值） | flag-route-evidence | 27／60 | 1347 | 1／26／0／0 | [51.85%, 51.85%] | 47／89.5／151／146.44／187.5／218.2／295 | 0／0 |
| 相容旗（非认证，仅非单值） | flag-route | 38／60 | 2321 | 2／32／4／0 | [47.37%, 47.37%] | 6／131／172.5／177.58／233.75／270.2／334 | 0／1 |
| 相容旗（非认证，仅非单值） | flag-route-evidence | 27／60 | 1144 | 1／26／0／0 | [51.85%, 51.85%] | 47／89.5／151／146.44／187.5／218.2／295 | 0／0 |
| W3 | flag-route | 30／60 | 2421 | 9／21／0／0 | [65.00%, 65.00%] | 28／95.5／124.5／125.43／163／191／228 | 0／1 |
| W3 | flag-route-evidence | 21／60 | 1298 | 2／19／0／0 | [54.76%, 54.76%] | 59／70／86／102.86／120／174／201 | 0／0 |
| W3 净子差 <0 | flag-route | 0／60 | 0 | 0／0／0／0 | — | —／—／—／—／—／—／— | 0／0 |
| W3 净子差 <0 | flag-route-evidence | 0／60 | 61 | 0／0／0／0 | — | —／—／—／—／—／—／— | 0／0 |
| W3 净子差 0–4 | flag-route | 1／60 | 55 | 0／1／0／0 | [50.00%, 50.00%] | 191／191／191／191／191／191／191 | 0／0 |
| W3 净子差 0–4 | flag-route-evidence | 2／60 | 73 | 0／2／0／0 | [50.00%, 50.00%] | 79／90.25／101.5／101.5／112.75／119.5／124 | 0／0 |
| W3 净子差 ≥5 | flag-route | 29／60 | 2366 | 9／20／0／0 | [65.52%, 65.52%] | 28／95／124／123.17／157／180.6／228 | 0／1 |
| W3 净子差 ≥5 | flag-route-evidence | 19／60 | 1164 | 2／17／0／0 | [55.26%, 55.26%] | 59／70／86／103／117.5／175.6／201 | 0／0 |

### 表 3　首窗后受挫与二打一退化

吃子受挫统计占优队主动接触后守胜或同消。退化要求占优队由两席变一席，且对手仍为一席。

| 窗口 | 策略 | 命中局 | 主动接触受挫（次／局） | 2v1→1v1（局） | 退化后胜／和／负／截断 | 静步和局 |
| --- | --- | --- | --- | --- | --- | --- |
| W1 | flag-route | 6 | 6／3 | 0 | 0／0／0／0 | 5 |
| W1 | flag-route-evidence | 6 | 0／0 | 0 | 0／0／0／0 | 5 |
| W2（含 W1 同根） | flag-route | 16 | 61／14 | 0 | 0／0／0／0 | 14 |
| W2（含 W1 同根） | flag-route-evidence | 10 | 5／4 | 1 | 0／1／0／0 | 10 |
| W2a（拔席） | flag-route | 13 | 44／11 | 0 | 0／0／0／0 | 11 |
| W2a（拔席） | flag-route-evidence | 8 | 4／3 | 1 | 0／1／0／0 | 8 |
| W2b（定旗短路） | flag-route | 10 | 41／9 | 0 | 0／0／0／0 | 8 |
| W2b（定旗短路） | flag-route-evidence | 6 | 1／1 | 0 | 0／0／0／0 | 6 |
| W2（去 W1 同根） | flag-route | 15 | 61／14 | 0 | 0／0／0／0 | 13 |
| W2（去 W1 同根） | flag-route-evidence | 10 | 5／4 | 1 | 0／1／0／0 | 10 |
| 相容旗（非认证，含单值） | flag-route | 40 | 237／34 | 1 | 0／1／0／0 | 33 |
| 相容旗（非认证，含单值） | flag-route-evidence | 27 | 24／14 | 0 | 0／0／0／0 | 26 |
| 相容旗（非认证，仅非单值） | flag-route | 38 | 231／32 | 1 | 0／1／0／0 | 32 |
| 相容旗（非认证，仅非单值） | flag-route-evidence | 27 | 24／14 | 0 | 0／0／0／0 | 26 |
| W3 | flag-route | 30 | 106／27 | 2 | 1／1／0／0 | 21 |
| W3 | flag-route-evidence | 21 | 12／8 | 2 | 0／2／0／0 | 19 |
| W3 净子差 <0 | flag-route | 0 | 0／0 | 0 | 0／0／0／0 | 0 |
| W3 净子差 <0 | flag-route-evidence | 0 | 0／0 | 0 | 0／0／0／0 | 0 |
| W3 净子差 0–4 | flag-route | 1 | 4／1 | 1 | 0／1／0／0 | 1 |
| W3 净子差 0–4 | flag-route-evidence | 2 | 1／1 | 0 | 0／0／0／0 | 2 |
| W3 净子差 ≥5 | flag-route | 29 | 102／26 | 1 | 1／0／0／0 | 20 |
| W3 净子差 ≥5 | flag-route-evidence | 19 | 11／7 | 2 | 0／2／0／0 | 17 |

### 表 4　实局在场子数下探

| 策略 | 每局最小值（min／p10／p25／p50／均值／max） | 首退场（子数 p50／局） | 首 W3（同左） | 自然决胜（同左） | 静步和（同左） | ≤6／10／15／20 子根 |
| --- | --- | --- | --- | --- | --- | --- |
| flag-route | 11／21.9／24／28／27.75／37 | 31／30 | 31／30 | 19／9 | 29／51 | 0／0／0／23 |
| flag-route-evidence | 19／26.9／32.75／39.5／38.27／54 | 33／21 | 33／21 | 22／2 | 40／58 | 0／0／0／0 |
| 合计 | 11／22／26／32／33.01／54 | 32／51 | 32／51 | 19／11 | 34／109 | 0／0／0／23 |

### 同种子块差值区间

固定随机种子 12065824，60 个基础种子块有放回成对抽样 6,000 次。差值方向为证据旗路减旧旗路。得分率的最保守差界是新臂下界减旧臂上界至新臂上界减旧臂下界。下表展示关键差值，四表其余指标的逐项 95% 百分位区间、有效抽样次数及稀疏指标的条件区间见汇总 JSON。各臂先按自身首窗选出分母，窗口后的差值是描述量。T* 命中分母为空时相应比率无定义。

| 差值指标 | 实测差 | 95% 配对区间 | 有定义抽样 |
| --- | --- | --- | --- |
| 总手数均值（手） | -3.88 | [-22.25, +14.85] | 6000 |
| 140 手仍未自然结算（局） | +1.00 | [0.00, +3.00] | 6000 |
| W1 命中率（百分点） | 0.00 | [-10.00, +8.33] | 6000 |
| W1 得分率（百分点） | 0.00 | — | 5977 |
| W2 命中率（百分点） | -10.00 | [-25.00, +3.33] | 6000 |
| W2 得分率（百分点） | 0.00 | [-8.82, +9.09] | 6000 |
| W3 命中率（百分点） | -15.00 | [-31.67, +1.67] | 6000 |
| W3 得分率（百分点） | -10.24 | [-21.15, +1.19] | 6000 |
| W3 主动接触受挫（次） | -94.00 | [-136.00, -54.00] | 6000 |
| W3 退化（局） | 0.00 | [-4.00, +4.00] | 6000 |
| 每局最少在场子数均值（枚） | +10.52 | [+8.12, +12.95] | 6000 |
| ≤20 子根（根） | -23.00 | [-66.00, 0.00] | 6000 |

总手数均值的配对块差样本方差为 5569.70 手²。此面板无截断，表 2 的得分率上下界重合。

W1 的得分率差在 5,977 个分母均非零的抽样中，条件 95% 区间为 [−25.00, +25.00] 个百分点。余下 23 次至少一臂没有命中。

## 验收和复跑

| 项 | 结果 | 证据 |
| --- | --- | --- |
| A1 | 通过 | C1 四策略、240 局审计逐字节一致，SHA-256 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。通过 `tools/state.py` 的 `frozen_checks()` 单独核验 C2 无先验审计逐字节一致，SHA-256 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`。 |
| A2 | 通过 | seed 42 黄金日志 SHA-256 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。 |
| A3 | 通过 | 旧旗路 60／60 原生 replay、17,877 手；证据旗路 60／60、17,644 手。主面板零新对局、零轨迹复原。全量检查照常复算其固定验收用例。 |
| A4 | 通过 | 全量构建执行五组原生夹具，覆盖反胜、70 手静步和、截断上下界、同消与真假总部、W2a 投影与暂堵跳席、无窗胜负、两个行动队各自的公开残局胜势和 16／16 隐真置换。故意注入暗旗真值的 16／16 阳性对照均翻转 W1。 |
| A5 | 通过 | 回执四表及聚合 JSON。冻结种子块成对重采样 6,000 次。聚合复跑逐字节一致，汇总 SHA-256 `6dc243c875beaaf167937628217f0e4bbc493407ebda875b617a218d5683c4f4`。区间计算另有合成截断对照。 |
| A6 | 通过 | `core/`、`observe/`、`belief/`、`strategy/`、`config/`、`web/` 和 `sim/` 零改动。Python 只验证来源、编排回放和聚合结果。 |
| A7 | 通过 | 产品代码净增 0 行，测试文件及函数均在 500／60 行内；发布白名单与大小门槛通过，包大小 2,373,120 字节。 |
| A8 | 通过 | PowerShell 7 全量 check 退出 0，完整输出附后，回执索引已同步。 |

```powershell
pwsh -NoProfile -File tools/check.ps1
python -B tests/p0_3_conversion.py
```

- 实测耗时与吞吐。独立原生诊断含逐帧回放耗时 63.427 秒，约 1.89 局／秒、560 根／秒，子进程峰值工作集 12,079,104 字节。最终聚合复跑的原生阶段 65.105 秒，含配对重采样及写盘共 75.998 秒。全量 check 与 Python 进程峰值未测。
- 票文与实现的核对。票书 §4.1 引用的 C5b 脚本第 22–37 行只核验来源和手数；缺文件时本脚本才调用原生 `simulate` 依同一规则、观察和种子恢复。本机文件齐备，恢复路径本轮未实跑。票书 §3.2.1 指明通用应手函数会在入大本营或拔席处提前返回。本票依该裁定在测试侧投影，保持现役函数和回放格式不变。
- 未确认。QQ 兼容性和独立棋盘拓扑验证继续 pending。该面板全程无 ≤6 子决策根，公开残局求解计数为零。观察证据和冻结阻挡的短路只覆盖相应定义。不同棋手、亮旗规则、真人对局或因果效果均未测。
- 本次删除。无。
- 本票诊断所需新增批准。无。

## 全量检查输出

退出码 0，耗时 206.404 秒。

```text
board.cpp
rules.cpp
state.cpp
layout.cpp
core_smoke.cpp
正在生成代码...
board.cpp
rules.cpp
state.cpp
layout.cpp
mvp_core.cpp
正在生成代码...
board.cpp
rules.cpp
state.cpp
layout.cpp
decision_tie_audit.cpp
正在生成代码...
board.cpp
rules.cpp
state.cpp
layout.cpp
c2_evidence_tests.cpp
正在生成代码...
board.cpp
rules.cpp
state.cpp
layout.cpp
full_information_bench.cpp
正在生成代码...
board.cpp
rules.cpp
state.cpp
layout.cpp
full_information_endgame_bench.cpp
正在生成代码...
board.cpp
rules.cpp
state.cpp
layout.cpp
c5b_review_fixtures.cpp
正在生成代码...
board.cpp
rules.cpp
state.cpp
layout.cpp
p0_3_conversion.cpp
正在生成代码...
board.cpp
rules.cpp
state.cpp
layout.cpp
main.cpp
正在生成代码...
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
header_probe.cpp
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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.59817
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
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-2f65217b-8331-497b-b0bf-2e483ca5b940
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.8618
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-2f65217b-8331-497b-b0bf-2e483ca5b940\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-2f65217b-8331-497b-b0bf-2e483ca5b940\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.6992085
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=95F21D496E78CDC5D22E65F2BF48A42652E96BE15FE83D9B39844E86B6831E4C
board.cpp
layout.cpp
rules.cpp
state.cpp
hypothesis_archive.cpp
正在生成代码...
PASS hypothesis public reveal, rail turns, prior moves, control, isolation and rank inventory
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
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=1.527
integration_seconds=12.588
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2373120; hard limit=100000000; remaining=97626880
PASS dependency/include closure, file line budget, package whitelist; files=551 lines=66560 bytes=2373120
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.060s

OK
PASS task scope p0-3-conversion-diagnostics; changed paths=15
CHECK PASS elapsed_seconds=206.4039577
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

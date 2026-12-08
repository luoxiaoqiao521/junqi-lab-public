# T0 测量功效与面板冻结

## 校准开跑前锁定

独立的 P0-3c 与 M1 各有 24 个布局族，两档分别估计。实测 B−A、C−A 的块差端点方差最高为 0.097798，规划标准差取 0.312726。按配对块近似独立、两侧 5% Student t 检验计算，95% 半宽 5pp 需要 153 块，80% 功效检出 5pp 需要 309 块。迭代按同一功效检出 10pp，冻结 79 块。截断仍留在观察区间，实际功效可能进一步下降。

迭代种子 1932400000–1932400078，晋升种子 1934400000–1934400308。选用不同的新整数区间，先经历史扫描校验。校准前晋升面板使用 0 次。

校准按 P0-3c 的单席替换，三臂使用相同布局、首席、物理席轮换及被测席随机流。搭档及两敌手沿用冻结 v3，B/C 沿用同一份人谱聚合先验。第 400 手截断保持未决，亮旗和不亮旗各 79 块，共预定 1,896 局。按历史 0.3794 局/秒约需 83.3 分钟。启动命令将机时限为 115 分钟，并在完整块边界保存实际完成数。

校准每档分别报告 B−A 和 C−A。配对区间仍用 P0-3c 的 6,000 次整块 bootstrap 和截断上下端点，名义 95%。预测半宽取该档历史最高端点标准差对应的 t 半宽，加该对比两批历史较高的截断半界宽。实测半宽为区间总宽的一半。相对预测偏离超过 30% 要单独记原因。结果按实际区间报告，且本轮校准不创建晋升使用记录。

## 两批块差与规划功效

P0-3c 和 M1 的逐局冻结件各有 576 行。两批的基础种子与布局指纹互不重合。每个布局族的四席先按团队分求块均值，再取成对块差。胜、和、负分别计 1、0.5、0。第 400 手仍未决的局保留在分母，形成每块差值的上下端点。方差均用样本方差，分母为 23。两档共用各批布局，因此分档计算，不把它们当 48 个独立块。 [P0-3c 冻结件](../review_inputs/p0-3c-certified-paired.jsonl) · [带块端点的规划数据](../review_inputs/t0-power.json)

| 面板／档 | 配对 | 块差有限界（pp） | 低端／高端样本方差（队分平方） | 79 块 95% 采样半宽／80% 最小效应（pp） |
| --- | --- | ---: | ---: | ---: |
| P0-3c／不亮旗 | B-A | [+5.21, +6.25] | 0.093637／0.089674 | 6.85／9.77 |
| P0-3c／不亮旗 | C-A | [+5.73, +6.77] | 0.097798／0.093722 | 7.00／9.98 |
| P0-3c／不亮旗 | C-B | [-0.52, +1.56] | 0.003368／0.003142 | 1.30／1.85 |
| P0-3c／亮旗 | B-A | [+8.85, +8.85] | 0.088966／0.088966 | 6.68／9.52 |
| P0-3c／亮旗 | C-A | [+8.85, +8.85] | 0.088966／0.088966 | 6.68／9.52 |
| P0-3c／亮旗 | C-B | [+0.00, +0.00] | 0.000000／0.000000 | 未估 |
| M1／不亮旗 | B-A | [+23.96, +23.96] | 0.050159／0.050159 | 5.02／7.15 |
| M1／不亮旗 | C-A | [+24.48, +24.48] | 0.049564／0.049564 | 4.99／7.11 |
| M1／不亮旗 | C-B | [+0.52, +0.52] | 0.000651／0.000651 | 0.57／0.81 |
| M1／亮旗 | B-A | [-2.08, -1.04] | 0.067482／0.081409 | 6.39／9.11 |
| M1／亮旗 | C-A | [-2.08, -1.04] | 0.067482／0.081409 | 6.39／9.11 |
| M1／亮旗 | C-B | [-1.04, +1.04] | 0.002604／0.002604 | 1.14／1.63 |

两批暗档的 A 对照方差不一致。M1 的 B−A、C−A 分别约 0.0502 和 0.0496，P0-3c 约 0.0897–0.0978。亮旗差距较小，仍出现端点不对称。C−B 的差方差量级更低，P0-3c 亮旗观察到零方差。以上是各场景 24 块的估计，规划通用 A 对照时采用最大实测端点方差，未用低方差的 C−B 稀释。

规划模型为块差近似正态、独立同分布。临界值采用 95% 双侧 Student t。功效用标准正态加非中心参数 Δ√N/σ、再除以独立的 √(χ²/(N−1))，对 χ² 项作数值积分求得。数值核对包含 24 块临界值、零效应 5% 拒绝率和 79、153、309 三个整数边界。功效和半宽列以单一预定对比为单位。

| 块数／档 | 名义 95% 半宽（pp） | 80% 最小效应（pp） | 两臂局数／分钟 | 三臂局数／分钟 |
| ---: | ---: | ---: | ---: | ---: |
| 24 | 13.21 | 18.68 | 192／8.4 | 288／12.7 |
| 48 | 9.08 | 12.91 | 384／16.9 | 576／25.3 |
| 79 | 7.00 | 9.98 | 632／27.8 | 948／41.6 |
| 96 | 6.34 | 9.03 | 768／33.7 | 1,152／50.6 |
| 153 | 5.00 | 7.13 | 1,224／53.8 | 1,836／80.6 |
| 192 | 4.45 | 6.35 | 1,536／67.5 | 2,304／101.2 |
| 309 | 3.50 | 5.00 | 2,472／108.6 | 3,708／162.9 |
| 384 | 3.14 | 4.48 | 3,072／134.9 | 4,608／202.4 |

表按每块每臂 4 局和 C4a 的 768 局／2,024.138 秒估计单档开销。两档都跑时局数及机时加倍。24 块的保守规划半宽约 13.21pp，5pp 目标的 309 块两臂为 2,472 局、108.6 分钟。尺寸与主控粗算的差异来自实测较高的标准差、有限块数的 t 临界值和整数取整。

截断的端点差与统计区间宽度分开。309 块若实际独立块标准差升到 0.35，则同一名义目标约需 387 块。以当前标准差举例，如果 5pp 的可辨效果因截断保护界折损 0.52pp 或 1.04pp，309 块的功效约为 71% 或 60%，分别需约 385 或 492 块才能回到名义 80%。这些是敏感性情形。新策略、对家、敌手或截断率改变后，冻结数仍可复核，功效须按新条件解释。

## 历史种子清册与冻结

扫描冻结的 267 个本地 Git 引用及其可达历史中的 4,089 个公开文本对象，记录 13,559 条带来源的种子上下文整数候选和 78 条范围。同时对所有受检文本的整数词元实施每段两侧 100 万的保守空段检查，核对十六进制、下划线整数、文档闭区间、Python 字面 range 和 C++ seed 字面循环。迭代与晋升段未触发历史区间或整数保留检查，也互不重叠。词元清册刻意容纳种子上下文中的其它数字。本核对覆盖可追溯仓库证据与固化的 P0-3c、M1 台账。未留档的外部随机抽样无法据此追溯。 [完整清册与冻结引用](../review_inputs/t0-seed-inventory.json)

| 已记录的布局或测试来源 | 代表性可核实区间或封存方式 |
| --- | --- |
| 核心布局检查与冒烟 | 0–9999 含 seed42；其它精确常量依来源见清册 |
| 旧开发与生成实验 | 40000–40031，42500–42515，50000–50511，60000–60127，63000–63511，64000–64127，66000–66127，67000–67015，68000–68511，69000–69015，70000–70015，71000–71023，72000–72023 |
| 公开对照与伙伴实验 | 271000–271047，282000–282047，285000–285031，288000–288063，299000–299127，301000–301015 |
| C5 与 P0-3 自对弈审阅 | 900000–900059 |
| 早期 Wave 新布局 | 912262–912277，912601–912612，913401–913409，914501–914524 |
| 跨轮开发族 | 915601–915624 |
| 学生访问、Step A、B0 与较晚研究 | 1094000–1094023，1094200–1094231，1112200–1112207，1203400–1203431，2312000–2312015，34122500–34122531 |
| P0-3c／C4a | 12062000–12062023 |
| M1 新面板 | 12062100–12062123 |
| R768 | 11 张确认真阵按桌封存，属于固定布局，沿原授权保持隔离。清册只登记封存合同与路径指针 |

可先运行 `python -B -X utf8 tests/t0_power.py`，随后运行 `python -B -X utf8 tests/t0_seed_inventory.py --verify-record`，以冻结引用重算清册。

| 冻结输入 | 局面族数 | SHA-256 |
| --- | ---: | --- |
| [迭代清单](../../ops/iteration-panel-seeds.json) | 79 | `46742a9974fce134615db7e180d7e908a3098cbba53418e8198bc835c735d92a` |
| [晋升清单](../../ops/promotion-panel-seeds.json) | 309 | `aa4a5df9a69f60fb23039c5da913ba6523216db507d8a660fd546d7fc4b0379d` |

种子清单按原始字节比对。`tools/state.py` 以静态期待哈希核对，`ops/state.json` 登记实测哈希。晋升使用次数 0，追加规则与空日志已登记。 [使用纪律](../../ops/PROMOTION_PANEL.md) · [使用台账](../../ops/promotion-panel-uses.jsonl)

## 状态门禁与冻结对照

仓库实测 `python -B -X utf8 tools/state.py --write` 写出 2,723 字节，随后 `--check` 退出 0，两次原生检查合计 226.297 秒。隔离 Git 中分别篡改两份清单的一枚种子时，`--check` 和 `--write` 均以 1 退出并点名对应字段。两份清单按原始 CRLF 字节存档，主工作树清单原件保留完整。

- C1 四条审计逐字节一致，SHA-256 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。
- C2 夹具逐字节一致，SHA-256 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`。
- P0-3b 夹具逐字节一致，SHA-256 `a14d1b9a2d5154e21c842bb5b24d9c42c6c858e7b61ed7cc15a5bb9375f34281`。
- 黄金日志 SHA-256 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。
- `core/`、`observe/`、`belief/`、`strategy/`、`sim/`、`config/`、`web/`、`public_sdk/` 均无差异。

## 中断、核验与续跑

2026-12-06 18:58:45 UTC（东京次日 03:58:45），原日志记录不亮旗 74/79 块后停止。最后一份残局记录写于 18:58:54 UTC。旧会话没有留下退出码或汇总文件。日志没有异常栈，Windows 应用日志在核对窗口内也没有匹配的 Python 或裁判崩溃、挂起记录。现场证据与会话中断相符，具体退出信号无法恢复。

逐局核对了 74 个整块的 888 局。独立调用原生布局生成器重建 79 个种子的布局指纹与首席，与各组缓存及跨档预设核对。每个整块包含四席各 A/B/C 三臂，缓存通过种子、策略、结算字段、手数及逐席计数检查。原生无合法着的未决结算照合同保留。种子 1932400074 的四条残块记录为席 0 的 A/B/C 和席 1 的 B，已移出活动缓存并保留作复核证据。没有复用该块的残局。

2026-12-07 01:49:38 UTC 恢复。从不亮旗零起始索引 74（种子 1932400074）重跑整块，再补其余四块，随后按同一顺序运行亮旗。续跑使用独立后台进程，每局原子写入独立文件，整块齐备才进入分析。原冻结裁判、两档配置、冻结 v3、人谱先验和两份种子哈希均核对。续跑机时上限 75 分钟，加上原运行约 37.75 分钟仍在预登记的 115 分钟内。

恢复后，四条重跑记录均与移出的旧记录逐字节一致（剔除机时后使用相同 JSON 序列化），覆盖 A/B/C 三臂。前 888 份缓存再次比对原始文件 SHA-256，均一致。裁判每局以该种子重建布局和首手，以种子及被测席重建策略随机流。其余三席每局启动新冻结 v3 进程，关闭时钟选着。代码检查和四条实测支持按块续跑与连续运行使用同一确定性路径。逐手轨迹没有另行归档，整批没有重跑作第二份逐手对照。

## 校准结果

| 档 | 完成／计划块 | 臂 | 胜／和／负／截断 | 得分率有限界 |
| --- | ---: | --- | ---: | ---: |
| 不亮旗 | 79/79 | A | 60／16／238／2 | [21.52%, 22.15%] |
| 不亮旗 | 79/79 | B | 110／7／197／2 | [35.92%, 36.55%] |
| 不亮旗 | 79/79 | C | 114／4／196／2 | [36.71%, 37.34%] |
| 亮旗 | 79/79 | A | 67／12／236／1 | [23.10%, 23.42%] |
| 亮旗 | 79/79 | B | 103／6／207／0 | [33.54%, 33.54%] |
| 亮旗 | 79/79 | C | 104／6／206／0 | [33.86%, 33.86%] |

| 档／对比 | 有限样本差界（pp） | 95% 按块区间（pp） | 预测采样＋截断半宽（pp） | 实测区间半宽（pp） | 相对偏差 | 实测端点方差低／高 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 不亮旗／B-A | [+13.77, +15.03] | [+8.39, +20.57] | 7.00＋0.52 | 6.09 | -19.1% | 0.063940／0.062652 |
| 不亮旗／C-A | [+14.56, +15.82] | [+9.18, +21.20] | 7.00＋0.52 | 6.01 | -20.1% | 0.061871／0.061181 |
| 亮旗／B-A | [+10.13, +10.44] | [+3.16, +17.72] | 6.68＋0.52 | 7.28 | +1.1% | 0.100992／0.102737 |
| 亮旗／C-A | [+10.44, +10.76] | [+3.48, +18.04] | 6.68＋0.52 | 7.28 | +1.1% | 0.102737／0.104461 |

校准共 1,896 局、338,098 手。原运行日志创建到最后一条残局约 2,265.3 秒，恢复进程墙钟 2,598.580 秒。合计活跃墙钟约 4,863.9 秒，按完整交付局数计吞吐约 0.390 局/秒。已纳入分析的各局计时合计 4,844.159 秒。中断等待不计入机时。晋升面板使用 0 次。
续跑时 2026-12-07T02:31:04.6095311Z 读取 Python 驱动进程的累计峰值工作集 24.4 MiB。原运行和包括裁判、v3 在内的整体进程树峰值未测。

四项半宽都在预登记的 ±30% 偏差线内。不亮旗实测半宽比保守预测窄约 19%–20%，两个端点的块差方差均低于该档历史最大值 0.097798。亮旗半宽比预测宽约 1%，该档块差端点方差略高于历史最大值 0.088966，截断贡献则小于预估。

P1-1 在本次对冻结 v3 的单席替换口径下得到正向配对证据。采用相同人谱先验的 B（证据旗路）和 C（认证旗路）在两档相对原始常数接触项 A 的名义 95% 区间均高于零。两档按各自布局块报告，每个区间对应一个预登记对比。面板为迭代用途，晋升仍需独立冻结面板确认。

[逐局冻结件](../review_inputs/t0-calibration.jsonl) 与 [完整统计、续跑记录](../review_inputs/t0-calibration-summary.json) 保留可复算结果。逐局冻结件 SHA-256 为 `796c319f3953cd9260a28c49cb5ad8c8af40499808d7871fd1f695be235b743c`。独立校验了全部 1,896 条记录的键、布局指纹、首席、终局及席位计数，再从留档重算配对区间。暗档续跑检查点与最终汇总完全一致。

## 验收

| 项 | 结果 | 证据 |
| --- | --- | --- |
| A1 | 通过 | P0-3c 和 M1 各 24 个独立布局族，分档核对方差。79／153／309 块的求解与规划成本见上表。 |
| A2 | 通过 | 历史清册和两份清单零种子重叠。原生校准布局指纹亦未在两批历史面板出现。 |
| A3 | 通过 | 两份实际种子哈希与冻结值一致。两项篡改正例各自被 `--check`、`--write` 拒绝。 |
| A4 | 通过 | `ops/promotion-panel-uses.jsonl` 与追加规程已入库。晋升使用 0 次。 |
| A5 | 通过 | 两档各 79／79 块，四个半宽预测及相对偏差见校准表。 |
| A6 | 通过 | 报告两档 B−A、C−A 的按块区间与截断界。 |
| A7 | 通过 | 全量检查和 `state.py --check` 重跑，C1 四条、C2、P0-3b 均逐字节一致，黄金日志哈希不变。 |
| A8 | 通过 | 相对 `032088f` 核对 `git diff --name-only`，禁改产品目录零差异。 |
| A9 | 通过 | `tools/check.ps1` 与后续状态检查均退出 0，完整 check 输出见下。 |
| A10 | 通过 | 校准墙钟、逐局计时、吞吐及峰值内存测量范围见校准表后说明。 |

## 本次删除了什么

从校准活动缓存移出中断块的四份结果，重跑并生成完整块。被移出的原件留在本机复核目录。产品代码与历史冻结件无删除。

## 未确认项与批准

分析依赖两批历史各 24 块的方差与预设对手。规划功效仍会随实际块差方差、截断比例及对手变化。校准结论限定于预登记面板、两档规则和冻结 v3。程序的浏览器实际视觉表现、QQ 兼容性及独立拓扑未验证。本轮未联网、未安装依赖。交付无需额外批准，分支合并由主控决定。

## 全量检查

`tools/check.ps1` 外测 220.169 秒，之后的 `tools/state.py --check` 约 114.928 秒，均退出 0。构建日志中 `vswhere.exe` 未被当前命令环境解析，仓库已有的本机编译工具回退继续完成了构建、测试和打包。状态检查输出为 `PASS ops/state.json, all frozen comparisons match`。逐局和汇总件加入后再次独立运行范围检查，23 条变动路径通过。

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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.5292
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
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-5601d693-7f18-4d0e-afe6-5a019d8e4ca4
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.8413
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-5601d693-7f18-4d0e-afe6-5a019d8e4ca4\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-5601d693-7f18-4d0e-afe6-5a019d8e4ca4\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.9604047
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=29AF6CF11AAE4AB679A7B287A77B756FB269F0B96629E6124D0A57E7F1B40057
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
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=2.084
integration_seconds=15.510
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2375680; hard limit=100000000; remaining=97624320
PASS dependency/include closure, file line budget, package whitelist; files=551 lines=66648 bytes=2375680
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.062s

OK
PASS task scope t0-measurement-power; changed paths=21
CHECK PASS elapsed_seconds=219.2211172
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

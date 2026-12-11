# 票 BC `bc-big-capture`：第一阶段（四人全明）——大子吃到可被回击的格子：逐例判定（票书格式 2）

课程阶段为第一阶段，四人全明，底座 v3 移植。用户指出的错型是大子吃了敌子之后，同一格立刻被敌方拿掉。主控扫描 400 局 v3 自对弈（台账 P17），大子吃子 6,830 次，同格被回击 540 次。按 v3 子值计账，首轮回击后亏损 248 次，计入己队吃回后亏损 241 次。该扫描按事后结果挑例。本票按决策当时可见的条件选根，逐根比较实选捕获与次选空格着的配对续局。

## 依据

- 原生打印 主控扫描与 P17 计数：`docs/POINT_LEDGER.md`（P17 行），扫描脚本 `build/bigcap/scan.py`。
- 原生打印 SA 回执（零提名，K=13 时单候选 RMS 噪声 10.02pp，配对差 13.13pp）：`docs/REPORTS/sa-score-audit.md`。
- 分项记录接口的九项顺序「// position, combat, quiet clock, concealment, terminal, defense, counter, repeat, reply」：`sim/private_session.h:29`。
- 反击原始扣分量合计落点风险和 fork「counter+=w*(0.78*risk+fork);」，导出为负数「terminal,scored.defense,-counter」见 `private/v3_native/scoring.cpp:188`、`private/v3_native/scoring.cpp:207`。fork 可来自其他己子「for (const auto& [node,rank]:own_pieces)」及「if (best>=2.4) threats.emplace_back(best,best_source);」见 `private/v3_native/defense.cpp:82-129`。
- 评分记录为短名单外候选补算应着「if (!item.audit->in_shortlist) item.audit->terms[8]=evaluate_reply(&item);」见 `private/v3_native/choice.cpp:215`。
- SA 采集器的 v3 会话参数（预算 1000）「players.emplace_back(PrivateSessionInit{seat,rules,order,1000});」：`tests/sa/collect.cpp:20`；随机续局阵容「const auto heuristic=simulation_policy("heuristic-3-all");」：`tests/sa/collect.cpp:11`。
- v3 子值表（旗、雷、炸、兵…司）「28.0,2.2,7.6,4.9,1.15,1.65,2.45,3.5,4.8,6.5,9.2,12.2};」：`private/v3_native/player.h:19`。
- 四席两队，对家同队「inline int team_of(int seat) { return seat & 1; }」：`core/types.h:25`。

## 待测

- 选根条件在新对局中的出现率（每局多少根、每布局多少根）：小试测。
- 每根配对差的噪声与所需续局次数 K、布局间方差：小试测。

## 设计选择

- 选根用决策时的信息。v3 实选是旅长及以上吃敌子后留在该格，且 `-terms[6] > 0`，同时核心规则在模拟吃子后至少生成一手能立即移除该大子的合法敌着。仅有 counter 扣分而落点无移除着的根、无空格备选的根各计分母。
- 两臂为实选吃子和所有空格着中 v3 终分（静评＋0.58×应着）最高的一着，终分同值按坐标升序。正式续局另比较最高的其他吃子着。
- 核心规则按模拟吃子后的棋盘分类。B 为有炸弹且无更大敌子，C 为有更大敌子且无炸弹，D 为两者都有，E 为仅有同级互换。另记被吃目标的军衔、原格是否已受攻击及攻击者座位。
- 续局：heuristic-3-all 阵容（随机，K 由小试定）为主口径，v3 阵容 K=1 为参考；两臂共用随机数。
- 汇总：按类别的每根平均配对差，布局聚类自助区间；逐根区间不跨 0 的记"确认错着"／"确认好着"。确认例按布局分修复组与留出组，导出可回放的局面与该根的九项分解（看是哪一项让吃子排在前面）。
- 主控 400 局扫描的种子不复用；新种子。

## 小规模试验

单位：每根的团队得分配对差（百分点，吃子臂减次选臂）。δ＝3 个百分点。"明确"＝某类的平均配对差区间不跨 0，或整体落在 ±1.5 内。小试：不超过 10 分钟持锁，取约 50 根，测出现率、K、布局间方差，**预测**正式规模下各类区间半宽；然后**停票**汇报，主控确认后再跑正式检验（正式不超过 45 分钟持锁）。

## 约束

须守 C15（选根与分类只用决策当时的全明观察，不用之后的结果）、C20（全明下观察即全盘）、C12（冻结 Python v3 不改）。不改 `private/v3_native` 与 `sim/`；缺省选着、练习台、黄金日志、C1 逐字节不变。

## 做什么

0. 核依据；确认 SA 记录模式中候选的应着项覆盖，以及能否在 `tests/bc` 里沿用 SA 的对局与续局代码（复制或包含，不改 `tests/sa`）。
1. 小试（见上），停票。
2. 主控已批准正式 1,380 个新布局，heuristic-3-all K=8、v3 K=1，并计第二吃子臂。45 分钟持锁上限。用 1,999 次全布局族有放回重抽估计双侧 95% 区间，零根布局保留。截断的队分以 50pp 作点估计，区间传播 [0,100]pp 界。B、C、E 各按 δ=3pp 的明确门验收，D 与 B+C+D 合并值描述性报告。正式门以随机阵容为主，v3 为参照。
3. 复测预登记。按随机 K=8 的队分差提名最低 200 个负差根、最高 100 个正差根，同值按对局种子和手序。使用独立续局种子与 K=64，持锁上限 15 分钟，超预算按 2∶1 比例缩减两端。逐根以双侧 95% 有界均值区间（Bernoulli KL 反演，继续传播截断界）判定，区间完全负／正才记确认错着／好着。报同根 K=8 至 K=64 的回缩。按布局族哈希预分 80% 修复、20% 留出，确认好着作对照。

## 验收（预登记）
1. 选根只依赖决策当时的信息（有测试：把根之后的着法换掉，选根与分类不变）。
2. 原始记录可由校验脚本重算全部表。
3. 带票 Fast 与全量检查退出 0。未通过或不确定须写复盘。

## 结构变化
- 关键席：可回击者按"敌方下家／敌方上家"分开记（两敌席在对家之前或之后走）。
- 淘汰席、碰撞／吃子／亮旗：全明下碰撞确定；不亮旗档。
- 缓存冷／热：不引入缓存。

## 门的盲区
- 判定的是"这一着对次选"的单次替换，后续仍由续局阵容走；整体打法问题看不到（VF 教训），修改仍须另票整局配对。
- 只覆盖旅长以上的吃子；小子送吃不在本票。

## 范围
`tests/bc`、`tests/verify/bc-big-capture.py`、`config/bc-big-capture.json`、`docs/TICKET_BC.md`、`docs/REPORTS/bc-big-capture.md`、`ops/tasks/bc-big-capture.json`。
重算经 `python tools/cpu_lock.py -- <命令>`。

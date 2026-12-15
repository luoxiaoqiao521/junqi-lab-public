# 票 V5 `v5-search`：第一阶段（四人全明）——把价值搜索 V5 冻结进产品（可选、缺省关），并让 EV 能按对局直接比较搜索棋手（票书格式 2）

课程阶段：第一阶段，四人全明。V5（`v5rt`）＝V4（团队 negamax＋吃子静止延伸＋逐步加深，子力为主的估值）＋置换表／杀手着／历史排序＋铁路移动距离＋压旗威胁项。用户布局库留出发牌 1–100（各 200 局，两队互换）：V5 对 v3 99.5% [98.5, 100.0]，对 V4 同节点 72.0% [66.5, 77.2]、近同时 64.8% [58.5, 71.0]；V4 对 v3 98.0%。用户裁定 V5 为第一阶段基准（2026-12-12）；本票取代未派发的 V4 票。对局与棋力检验一律用用户布局库发牌。

## 诊断

- 机制：v3 每着只按一步打分加一个预测应着，位置项压过子力、死子仍记位置分（台账 P20、P21）；V4 向前搜索 2～3 层＋吃子延伸，交换与送死由搜索算出。判定器在 V4 自身对局上找出主因：90% 的损失来自"错过强制胜"（搜索视界不足）。V5 以排序与置换表多搜约 0.6 层，并用当前阻挡下的真实压旗威胁补上搭档之后才行动的敌席。
- 可回放例子：V5 对 V4 的库布局对局 `build/arena/runs/final-v5-v4.jsonl`（发牌 1–100，记录布局序号与先手席）；判定器例子见 `build/judge/recall-show100.txt`（如 `build/show100/g99000063.jsonl` 第 14 着工兵飞撞军长，损失 16.4）。
- 快查产物：`build/arena/runs/final-v5-v3.jsonl`、`build/arena/runs/final-v5-v4.jsonl`、`build/arena/runs/final-v5-v4x2.jsonl`、`build/dispatch/v5-judge-strictness.md`。

## 依据

- 原生打印 V5 原型源码（搜索与估值）：`build/dispatch/v5-prototype.h`（SHA-256 14ef9afc…；`Config` 取 `rail=true, threat=true, lmr=false`）；对局驱动 `build/dispatch/v5-arena.cpp`（SHA-256 908d5bda…）。
- 原生打印 留出集对局记录：`build/arena/runs/final-v5-v4.jsonl`（SHA-256 61f27d78…）、`build/arena/runs/final-v5-v3.jsonl`（SHA-256 83e1985f…）、`build/arena/runs/final-v4-v3.jsonl`。
- 原生打印 布局库：`data/derived/layout-lib/layouts.txt`（1,615 个去重布局，文件 SHA-256 cbe65b27…）、`data/derived/layout-lib/manifest.json`；解析器 `tools/chain_h_formats.py`。
- 原生打印 相关入口的调用方搜索：`build/dispatch/v4-callers.txt`。
- 四席两队「inline int team_of(int seat) { return seat & 1; }」：`core/types.h:25`。
- 全明观察可重建完整局面「inline std::optional<State> visible_terminal_board(const Observation& view) {」：`sim/visible_terminal.h:10`。
- EV 的证明钩子即由观察重建局面「const auto board=visible_terminal_board(d.view);」：`tests/ev/overrides.h:42`。
- EV 整局模式只按覆盖规则的改着数判定两局是否相同（I036）「return [[pair(r["off"], r["on"], team, not r.get("panel", r)["changed"])]」：`tests/ev/statistics_ev.py:56`；改着计数只来自覆盖提议「++changed;」：`tests/ev/match.cpp:86`。
- EV 只接受 v3 底座「require(entry["base"] == "v3-native" and isinstance(rules, list)」：`tests/ev/run.py:50`。
- v3 底座会话预算参数 1000「players[seat]=std::make_unique<v3::Player>(PrivateSessionInit{seat,rules,order,1000});」：`tests/v3m/native.h:30`。
- 产品选着点（v3 私有棋手）「const bool chosen=private_players ? private_players.choose(observation,m) : scorer.choose(policy_rng,m);」：`sim/main.cpp:86`；全明覆盖规则读观察配置「intruder_guard::Guard guard{full && private_players ? intruder_guard::mode(parse_json(ot)) : intruder_guard::Mode::Off};」：`sim/main.cpp:77`。

## 待测

- 产品 V5 与原型是否逐局相同：第 0 步用原型驱动的同一发牌（库布局 1–100）重放 `build/arena/runs/final-v5-v3.jsonl` 的前 20 副，逐局比较胜负与局长；不同即停回主控。原型已只读观察（`visible_terminal_board`），置换表按代际失效，结果只依赖局面。
- 开关放在 `simulate-full` 的棋手选择层，缺省关闭，四暗下拒绝启动。
- 每着耗时：原型约 217 毫秒／着（2 万节点，10 进程并行），威胁项使每次估值为四席生成着法。第 0 步测单进程 P50／P99，写进回执；不设绝对时延门。
- EV 按库布局每副两局换队，先手固定。正式两项主比较和双倍节点核对合计批准 2.5 持锁小时，单块不超过 20 分钟。

## 设计选择

- 冻结即原样：估值常数、铁路距离表、威胁权重 6.0、置换表 2^20 项、静止延伸 6 层、逐步加深上限 16 层与原型相同；常数写入 `config/v5-search.json`，缺值拒绝启动（红线 6）；节点预算为配置值，确认用 2 万。
- 布局：一律从 `data/derived/layout-lib/layouts.txt` 发牌（每副 4 个不同布局＋先手席，由发牌种子决定，与 `build/dispatch/v5-arena.cpp` 相同），每副两队互换；随机生成布局不用于棋力检验。
- EV 修 I036：两臂是否相同按着法序列哈希判定；臂设定不同而全部轨迹相同即停。新增 `match` 模式：处理队对基准队，每副同先手两队互换。
- 对照臂：同根同预算的零叶值搜索（非终局叶值为 0，其余与 V5 相同），满足 C14。
- 公平：两臂同节点预算（可复现）；回执必报基准加倍预算的结果和实测每着耗时，不作门。不用墙钟作预算，因同种子同预算须逐着可复现。

## 小规模试验（棋力门必需）

- 量与尺度：每局队分（胜 1、和 0.5、负 0），单位为百分点；按发牌配对（两队互换的两局为一对）做区间。
- δ：对第一阶段底座（v3＋证明钩子＋第一次应对即炸），δ = 10 个百分点（高于 50%）；对零叶值搜索 δ = 5 个百分点。
- "明确"：95% 区间下界高于 50%＋δ/2，或整体落在 50%±δ/2 内。
- 小规模试验：新发牌种子段 50 副（100 局）各比一次；按留出集 99.5% 的量级预测正式规模（400 副）区间半宽约 2 个百分点，足够明确。小试发牌 53021001–53021050。试验后停票汇报，主控确认后再以 53031001–53031400 跑正式检验。两项主比较以发牌聚类，在 25%、50%、75%、100% 查看。达到明确判据即结束该项。

## 本轮正式检验裁定（2026-12-13）

- 各项取第一个登记查看点（100 副、200 局），区间按原登记的 25% 信息比例计算。正式运行总墙钟上限 60 分钟，计入双倍节点核对。到期未完成的部分记为未运行。

## 约束

- C14：用于选着的搜索须有叶值与吃子延伸，并在同根同预算下对零叶值搜索比较——本票的对照臂。
- C15：V5 只在全明（全部身份可见）下使用，不在四暗中按采样世界求解；四暗下开关拒绝启动。
- C20：逐着判定只用决策时观察；全明观察含全部身份，判定结果只作全明诊断，不进四暗评分。
- C12：冻结的 Python v3 不改；C01：不改 `sim/decision.h` 的一层叶值选着。
- 练习台（四暗）、缺省选着、黄金日志、C1 逐字节不变；不改 `private/`。

## 做什么

0. 核依据与待测；读 `build/dispatch/v5-prototype.h`、`build/dispatch/v5-arena.cpp`、`tests/ev`、`sim/main.cpp`、`docs/EVALUATOR.md`。做原型对照（待测第 1 条）与耗时探针。
1. `sim/v5_search.h`：只接受 `Observation`，经 `visible_terminal_board` 重建；常数读配置；构造局面测试（吃子交换、送死不选、当手夺旗、铁路一步可达的压旗威胁、节点预算耗尽返回已完成层）。
2. 产品开关（缺省关），全明对局可选 V5 为某队棋手。
3. EV：搜索棋手臂、零叶值臂、`match` 模式、库布局发牌、I036 修正；同臂对照（v3 对 v3、V5 对 V5 轨迹相同、差值恰为 0）；已有 IB 确认配置结果不变。
4. 对局前快检（秒级，每次正式对局前自动跑）：10 副发牌内无非法着、无异常、无超预算；同一观察重复两次选着相同；V5 接口只接受 `Observation`（编译期无 `State` 入参）；每着记录根值，供诊断包回溯（不进选着）。
5. 小规模试验后停票汇报；主控确认后跑预登记确认：V5 对第一阶段底座（主门），V5 对零叶值搜索（C14 对照）。

## 验收（预登记）

1. 原型对照逐局相同（或差异经主控裁定）；同臂对照恰为 0；IB 确认配置结果不变；对局前快检全部通过。
2. 主门：V5 对第一阶段底座每局队分 95% 区间下界 > 55%（库布局发牌，正式 400 副 800 局，新发牌种子段）。
3. C14 对照：V5 对零叶值搜索下界 > 52.5%。
4. 带票 Fast 与全量检查退出 0；未通过须写复盘。

## 结构变化（行为票）

- 关键席：搜索按队交替建模，敌两席、我两席都在搜索树内；压旗威胁项对四席都生成着法，含搭档之后才行动的敌席；淘汰席由规则核心跳过（`step` 处理）。
- 碰撞／吃子／亮旗：交换由静止延伸算到安静局面；夺旗即终局分；不亮旗档与亮旗档都由规则核心处理。
- 缓存冷／热：置换表按每着代际失效，不跨着复用结果；每着从观察重建局面，无冷热差异。

## 门的盲区

- 原型对照：能抓到观察重建漏字段或常数抄错；抓不到两边共有的估值错误。
- 主门：能抓到整体棋力退步；抓不到四暗下的表现（本票不涉及四暗）。
- C14 对照：两臂保留相同的吃子延伸，检验非终局叶值贡献。权重优化留给后续调参。

## 范围

`sim/v5_search.h`、`sim/main.cpp`、`config/v5-search.json`、`config/ev-confirm-v5.json`、`tests/ev`、`tests/verify/v5-search.py`、`docs/EVALUATOR.md`、`docs/TICKET_V5.md`、`docs/REPORTS/v5-search.md`、`ops/tasks/v5-search.json`。
重算经 `python tools/cpu_lock.py -- <命令>`；本票使用主控预置、经 SHA-256 核验的只读布局库副本。

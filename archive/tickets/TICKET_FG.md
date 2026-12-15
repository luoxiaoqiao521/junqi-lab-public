# 票 FG `fg-forge`：第一阶段（四人全明）——快速迭代引擎"锻炉"：自动找问题、序贯检验快速判胜负、冠军阶梯，以 V5 为冠军跑第一代候选（票书格式 2）

用户要求（2026-12-12）：规则写清、无歧义；以 V5 为目标，最快找到问题、最快迭代；自建专用装置把各类问题的观测做到极致；棋手与迭代引擎一同持续进化；"V5 强 10000 倍"。本票把"10000 倍"定为可测目标：同节点预算下对 V5 的胜负赔率 10000:1，即 Elo +1600（Elo 定义的期望赔率为 10^(ΔElo/400)）。直接对 V5 测 99.99% 不可行，故按代链式测量（每代对上一代冠军），并用让子（给 V5 更多节点）保持对局有信息量。本票不保证达到该目标，只保证每一代的收益与代价都被如实测出。

## 诊断

- 机制一（迭代慢）：现行循环每个候选固定 200 局（约 6–10 分钟持锁），候选由人手写、手动排队，结果只有胜率；判定器与配对续局分散在临时脚本里（`build/judge/`），一次精度检验要人工串起 4 步。
- 机制二（V5 的已知问题，均有产物）：判定器在 V4 自身对局上 90% 的损失来自"错过强制胜"（视界不足）；V5 的压旗威胁项每次估值为四席生成着法，每着耗时约为 V4 的两倍，故同节点 72.0%、同时间只剩 64.8%；判定器损失 <2 的结论是噪声，≥2 才真实（+0.086 [+0.036, +0.139]）。见 `build/dispatch/v5-judge-strictness.md`、`build/judge/recall-show100.txt`。
- 可回放例子：`build/arena/runs/final-v5-v4.jsonl`（发牌 1–100，V5 对 V4，记录布局序号与先手席）；`build/show100/g99000063.jsonl` 第 14 着工兵飞撞军长（判定损失 16.4）。
- 快查产物：`build/arena/runs/final-v5-v3.jsonl`、`build/arena/runs/final-v5-v4x2.jsonl`、`build/judge/precision.py`。

## 依据

- 原生打印 V5 冠军原型（搜索与估值，`Config` 取 `rail=true, threat=true, lmr=false`）：`build/dispatch/v5-prototype.h`；对局驱动 `build/dispatch/v5-arena.cpp`；V4：`build/arena/v4.h`。
- 原生打印 判定器、续局与精度脚本：`build/dispatch/v5-judge.cpp`、`build/dispatch/v5-rollout.cpp`、`build/dispatch/v5-precision.py`；精度原始数据 `build/judge/v5j`、`build/judge/v5tr`。
- 原生打印 留出集对局：`build/arena/runs/final-v5-v3.jsonl`、`build/arena/runs/final-v5-v4.jsonl`、`build/arena/runs/final-v5-v4x2.jsonl`、`build/arena/runs/final-v4-v3.jsonl`；人工发现台账来源 `build/show100/tactics.jsonl`、`build/show100/moments.jsonl`。
- 原生打印 布局库：`data/derived/layout-lib/layouts.txt`（1,615 个去重布局，文件 SHA-256 cbe65b27…）、`data/derived/layout-lib/manifest.json`。
- 四席两队「inline int team_of(int seat) { return seat & 1; }」：`core/types.h:25`。
- 规则档（第一阶段对局用，唯一来源为规则核心）：行棋顺时针「"turn.order": "cw",」：`config/ruleset-selfplay-cw.json:25`；炸弹碰军旗双亡（冲突待定 R4）「"combat.bomb_vs_flag": "both_removed",」：`config/ruleset-selfplay-cw.json:27`；炸弹碰地雷双亡（待定 R5）「"combat.bomb_vs_mine": "both_removed",」：`config/ruleset-selfplay-cw.json:28`；非工兵撞雷地雷保留「"combat.mine_survives_non_engineer": true,」：`config/ruleset-selfplay-cw.json:29`；军旗被移除即该席出局「"elim.flag_removed_eliminates": true,」：`config/ruleset-selfplay-cw.json:30`；出局席棋子移除「"elim.piece_handling": "removed",」：`config/ruleset-selfplay-cw.json:32`；不可攻击同队「"ally.attack": false,」：`config/ruleset-selfplay-cw.json:34`；无碰撞 70 手判和「"draw.no_progress.limit": 70,」：`config/ruleset-selfplay-cw.json:35`，碰撞清零「"draw.no_progress.reset_on": "collision",」：`config/ruleset-selfplay-cw.json:37`；模拟器 3000 手截断「"sim.truncation_cap": 3000」：`config/ruleset-selfplay-cw.json:40`。
- 碰撞判定（实验取值）：攻行营非法「D 在行营：该走法非法。」：`docs/COMBAT_PRECEDENCE.md:11`；炸弹碰其余子双亡「其余：双方都移除。」：`docs/COMBAT_PRECEDENCE.md:21`；工兵排雷「A 是工兵：A 存活，地雷移除。」：`docs/COMBAT_PRECEDENCE.md:24`；夺旗「A 存活，军旗移除，进入淘汰流程。」：`docs/COMBAT_PRECEDENCE.md:30`；同级同亡「等级高者存活，低者移除；等级相同则双方都移除。」：`docs/COMBAT_PRECEDENCE.md:33`。
- 全明观察可重建完整局面「inline std::optional<State> visible_terminal_board(const Observation& view) {」：`sim/visible_terminal.h:10`。
- 现成强制胜证明器及产品用法（深度、节点预算参数）「const auto claim=tactical::analyze(state,rules,{5,250000});」：`sim/main.cpp:42`；证明器预算参数「uint64_t nodes=250000;        // Includes table hits, draw tie breaks and proof checks.」：`sim/tactical_search.h:10`。
- v3 底座会话预算参数 1000「players[seat]=std::make_unique<v3::Player>(PrivateSessionInit{seat,rules,order,1000});」：`tests/v3m/native.h:30`。

## 待测

- 序贯检验省多少局：第 0 步用已有 `final-v5-v4.jsonl` 按发牌顺序回放统计量，报告在第几副停；若与固定 200 局相比不省一半以上，停回主控。
- 问题库测试速度：一个候选跑完全部库局面所需秒数（第 0 步测）；超过 5 分钟则抽样子集作快筛，写进回执。
- 加速候选的真实收益：每秒节点数的提升按固定局面集测（第 0 步）；同节点下选着必须与 V5 逐着相同（同深度），否则不算加速候选。
- 证明器钩子每着耗时：第 0 步在 200 个库局面上测；用于候选前写进回执。
- 与 V5 票工人共用 CPU 锁：本票作业按 ≤20 分钟分块，块间释放锁；`data/derived/forge/PAUSE` 存在时不起新块（主控用它给 V5 票让路）。

## 设计选择

- 锻炉五件（全部 C++ 走规则核心，Python 只编排与出表，不写规则）：
  1. 棋手插件：`Move choose(const Observation&, const Rules&, Budget)`，只经 `visible_terminal_board` 重建局面；同一可执行文件内注册多棋手；常数与开关读 `config/forge.json`，缺值拒绝启动。
  2. 对局台：库布局发牌、两队互换、先手席随发牌种子；按发牌对（两局）做五元组（pentanomial）统计的序贯概率比检验（GSPRT，Fishtest 公开公式自写，模拟验证错误率）；默认 elo0=0、elo1=+20、α=β=0.05，均为配置值。另有同时间档：按固定局面集测出的每秒节点数折算各自节点预算（确定性，可复现）。
  3. 问题观测台：每场自动出诊断包——裁判事件标签（旗如何丢、子因何而失：攻击失败、触雷、炸弹兑、白送；带规则证据状态，R4、R5 待定者标出）；严格判定（损失 ≥2、相邻两深度都成立）；回溯定因（对局中每着记录根值，失旗或大损前 16–24 手含搭档二分查找最早一次队值下跌 ≥2）；失旗前切片；按反驳主变中丢失之物分类；按频次×损失排序。
  4. 问题库：从冠军对局抽取经验证的局面（损失 ≥2、两深度成立、抽样配对续局确认），存为局面＋最佳着＋反驳主变；候选先跑问题库（秒级快筛），再进序贯对局（分钟级）。
  5. 冠军阶梯：接受者成为锻炉内冠军，记 Elo 链与锚点（v3、V4、V5）；让子对局保持信息量；全部候选（含阴性）只追加记 JSONL（格式、规则与观察配置哈希、程序版本、种子、布局序号）。冠军只在锻炉内晋升；进产品须另开票（C14 对照与 EV 预登记确认）。
- 锻炉自身进化：记四项元指标——每个结论的持锁分钟数、A/A 假接受率、序贯结论与 400 副确认的一致率（抽样）、每持锁小时新增的已验证问题局面数；对锻炉的改动以"缩短结论时间且不降低可靠性"为接受条件，同样记 JSONL。
- 第一代候选（每个单独对冠军 V5 检验，再组合）：G1 零分配走子与增量更新（同深度选着与 V5 逐着相同，只比同时间）；G2 压旗威胁改为从旗口沿铁路反向扫描（估值与 V5 逐值相同，只比同时间）；G3 根节点先跑强制胜证明器（C14 证明钩子例外）；G4 产生一步碰旗威胁的着延伸 1 层（有上限）；G5 主变搜索＋渴望窗口；G6 静止延伸中按军棋碰撞表（含炸弹、地雷、工兵）的交换计算剪掉必亏吃子；G7 按阶段的逻辑回归估值拟合（冠军自对弈局面、结局为标签，留出验证）。不用全局 SPSA（C02）。
- 不做四暗：本票只在全明下；四暗原型另案。

## 小规模试验（棋力门必需）

- 量与尺度：每局队分（胜 1、和 0.5、负 0），以 Elo 为单位（由发牌对五元组统计换算）。
- δ：+20 Elo（约 2.9 个百分点）。
- "明确"：序贯检验到达接受 H1（≥ elo1）或接受 H0（≤ elo0）的边界；1,000 副仍未定记"不定"，按阴性保留。
- 第 1 阶段（建锻炉）完成后停票汇报（含 A/A 与 V5 对 V4 的序贯结果，预测第一代候选平均所需副数与持锁时间）；主控确认后才开第 2 阶段（第一代候选，最多 7 个单项＋1 个组合，总持锁不超过 6 小时），第 2 阶段结束再停票汇报。

## 约束

- C14：进产品的选着搜索须有叶值与静止延伸，并对零叶值搜索比较；锻炉内候选不进产品，晋升产品时补。G3 属证明钩子例外。
- C15：只在全明下；不在四暗中按采样世界求解。
- C20：全明观察含全部身份，判定与标签可由决策时观察算出；只作全明诊断，不进四暗评分。
- C02：不做全局线性 SPSA 调参；G7 按项拟合并留出验证。
- C12：冻结的 Python v3 不改；C01：不改 `sim/decision.h`。
- 红线 5：棋手只收 `Observation`；红线 8：布局库内容不打印进日志、回执或对话，只报计数与哈希；产物写 `data/derived/forge/`（本机）。
- 不碰 V5 票范围（`sim/`、`tests/ev`、`config/v5-search.json`、`config/ev-confirm-v5.json`、`docs/EVALUATOR.md`、`ops/worktree-assets.json`）。

## 做什么

0. 核依据与待测（一小时内的可行性探针：序贯省局、问题库速度、每秒节点数、证明器耗时），一次列全冲突。
1. 棋手插件与对局台；复现 `final-v5-v3.jsonl`、`final-v5-v4.jsonl` 前 20 副逐局相同（胜负、局长、布局序号）。
2. 序贯检验：错误率模拟（各 ≥2,000 次）、A/A（V5 对 V5 轨迹相同、差值恰为 0、不接受 H1）、V5 对 V4 序贯结论与停止副数。
3. 观测台与问题库：复现判定器召回（78 局展示对局：P20 226/226、P21 332/358、P19 228/303，损失 ≥1）与精度表（370 根：≥2 档 +0.086 [+0.036, +0.139]）；从 V5 对局抽取 ≥200 个已验证问题局面。
4. 诊断包样例一份（V5 对 V4，含两栏结构：决策时可算／事后），`docs/FORGE.md` 写用法。
5. 停票汇报（第 1 阶段）。主控确认后：第一代候选 G1–G7 各自序贯检验、组合检验、问题库通过率与 Elo 相关性，停票汇报（第 2 阶段）。

## 验收（预登记）

1. 复现：前 20 副逐局相同；A/A 恰为 0；错误率模拟落在 α、β 的 1.5 倍以内。
2. 序贯：V5 对 V4 得出接受 H1，报告停止副数与持锁分钟。
3. 观测：召回三数与精度表复现；问题库 ≥200 个已验证局面，V5 在库上通过率记为基线。
4. 第 2 阶段：每个候选有序贯结论（接受／拒绝／不定）与同时间档结果，全部入 JSONL；不要求任何候选必须胜出。
5. 带票 Fast 与全量检查退出 0；未通过须写复盘。

## 结构变化（行为票）

- 关键席：棋手按队交替搜索，敌两席、我两席都在树内；回溯定因含搭档的着；淘汰席由规则核心跳过。
- 碰撞／吃子／亮旗：标签与交换计算按规则档的碰撞判定；R4、R5 相关标签带"待定"标记；不亮旗档。
- 缓存冷／热：置换表按每着代际失效；问题库与统计只追加，不复用旧结论作新结论。

## 门的盲区

- 复现门：能抓到发牌、棋手接线错误；抓不到两边共有的规则错误。
- 序贯门：能快速分辨 ≥20 Elo 的差别；抓不到更小的收益，也抓不到只对其他对手有效的改动（对手池只有冠军与锚点）。
- 问题库：能快速发现回退；抓不到库外的新类问题（靠观测台补库）。

## 范围

`tests/forge`、`tools/forge.py`、`tools/build_targets/forge.target`、`config/forge.json`、`docs/FORGE.md`、`docs/TICKET_FG.md`、`docs/REPORTS/fg-forge.md`、`ops/tasks/fg-forge.json`、`tests/verify/fg-forge.py`。
重算经 `python tools/cpu_lock.py -- <命令>`，按 ≤20 分钟分块；产物写 `data/derived/forge/`。

## 裁定（主控 2026-12-12）
1. 检验设计：你的可达性证明成立——elo1=+20 时每副 LLR 上限 ln(s1/s0)，最早第 53 副才能接受 H1，"比 200 局省一半"对大效应不可达，是主控票书错误。改为两段序贯，仍以发牌对五元组为样本：快筛 S：elo0=0、elo1=+60、α=β=0.05；确认 C：elo0=0、elo1=+20、α=β=0.05，只对 S 接受 H1 的候选、或配置标为"预期小收益"的候选（如按项拟合）运行。上限各 1,000 副，未定记"不定"。
2. 撤销"省一半"门。改报：两段各自在真实 Elo ∈ {−20, 0, +10, +20, +30, +60, +160} 下的平均所需副数（每点模拟 ≥2,000 次）、错误率（须在 α、β 的 1.5 倍内），并与固定 200 局对照；V5 对 V4 用 S 段复算停止副数。
3. 复杂度：入口放 tests/forge（如 tests/forge/forge.py），范围删去 tools/forge.py；保留 tools/build_targets/forge.target。complexity_allowance 改为 {"product_lines": 0, "tools_files": 1, "tools_lines": 1}，理由"forge 原生构建目标一行"。
4. 78 局判定：主控已把主树 build/judge/show100 的 78 对 .out/.done 复制到你的工作树 build/judge/show100/；原判定预算 100,000 节点（judge.exe 100000 <log>）。召回复现以这 78 局为准。
5. 预算：第 1 阶段（建锻炉与验证）总持锁 ≤3 小时，≤20 分钟分块，块间检查 data/derived/forge/PAUSE。
6. 你的复盘建议采纳：主控另行给 ticket_lint 加"序贯检验最早可接受副数"可达性检查。

主控补充裁定 2（规则第 2 版，用户 2026-12-12 裁定；请同样原文追加到 docs/TICKET_FG.md 的"裁定"节）：
1. 规则：用户裁定司令阵亡亮旗、无碰撞判和上限 71。RV2 票正在新增 config/ruleset-selfplay-cw-v2.json（只改这两项）。锻炉把规则档做成配置项（缺值拒绝启动）；第 1 阶段的复现与校验继续用 config/ruleset-selfplay-cw.json（历史对局是第 1 版下打的）；第 2 阶段起所有新测量用第 2 版，RV2 合并后主控会把你的分支变基到含第 2 版的 main 并改基线。
2. 第 2 阶段候选追加 G8（判和时钟）：搜索与估值读无进展计数；计数接近上限时，领先队优先能逼出碰撞的着，落后队优先拖延与避免碰撞；只在全明下生效；按同节点与同时间两档检验。依据：V5 对 V4 留出集 200 局有 8 局无进展和局，和局计 0.5 分。
3. 亮旗在全明下不增加信息，第 2 阶段不为它单设候选；四暗原型另案（届时司令价值要计"亮旗暴露"代价，击杀敌司令计"旗位公开"收益）。
4. 第 2 阶段候选上限相应改为 8 个单项＋1 个组合，总持锁仍 ≤6 小时。

主控裁定 3（FG 第 2 阶段开始；请原文追加到 docs/TICKET_FG.md 的"裁定"节）：
1. 主控已把 codex/fg-forge 变基到含规则第 2 版的 main（9dae805），票基线改为 9dae805（提交已在分支上，范围与 lint 通过）。先 git pull/确认 HEAD，再开工。
2. 第 2 阶段全部新测量用 config/ruleset-selfplay-cw-v2.json。先用 50 副（S 段发牌段之外的新种子）在第 2 版下重测冠军 V5 对 V4，与第 1 版结果并列报差异。
3. 候选 G1–G8 各自对冠军 V5：G1、G2（加速类）只测同时间档；G3–G8 只测同节点档；最后对接受者的组合各测两档。序贯两段按裁定 1（S：0/+60；C：0/+20，仅对 S 接受或标为预期小收益者）。
4. 诊断：全量判定只给 S 或 C 接受的候选与最终组合；其余只出结局统计与裁判标签。
5. 预算：第 2 阶段总持锁 ≤6 小时，≤20 分钟分块，块间查 data/derived/forge/PAUSE；超预算先停。
6. 接受者在锻炉阶梯内晋升为新冠军（记 Elo 链），不改产品。完成后补格式 R 回执、提交、停票。

主控裁定 4（取代裁定 3 的预算与排程；用户新规：每次运行 60 分钟内完成且产出结论，否则不做。请原文追加到票书"裁定"节）：
第 2 阶段改为"一个 60 分钟循环"，验证常设循环的做法，不再一次跑完 G1–G8。
1. 时间表（墙钟，硬上限 60 分钟）：0–3 构建与快检；3–7 哨兵（A/A 10 副：冠军对自身，不得接受 H1；已知效应 20 副：V5 2 万节点对 V5 1 万节点，须判出 2 万更强）；7–51 快筛；51–55 价值校准拟合；55–60 批次报告。任何一步超时即截断，记"未运行"。
2. 批量自动定：k = floor(快筛预算副数 / 期望 S 副数)。快筛预算 = 44 分钟 ÷ 实测每副秒数（本次用 6.58 秒，约 400 副）；期望 S 副数取 FORGE.md 模拟表 0 Elo 行（90.06）。故本循环 k=4。下限 3（不足则不开循环），上限 6。每个循环结束用实测每副秒数和实际停止副数重算下一循环的 k。
3. 本循环候选（按"一小时内可判、收益期望较大"挑）：G3 根节点证明器、G4 碰旗威胁延伸、G8 判和时钟、G2 反向扫描压旗威胁（G2 只测同时间档，其余同节点档）。四个候选按 10 副一块轮流推进，各自越界即停；每个候选上限 150 副，到上限未定记"不定"，存入待定表。
4. C 段（0/+20）不在本循环跑完：S 接受者转入"跨循环确认"，每个循环给它留出剩余预算继续累积 LLR，越界即出结论；本循环只报 S 结论与 C 的部分 LLR。
5. 校准：规则第 2 版下重测 V5 对 V4 改为只在哨兵外做 20 副对照（与第 1 版并列）。价值校准：用本循环全部对局的局面，按阶段拟合"V5 估值 → 胜率"的逻辑回归，留出 20% 报 Brier，供判定器把损失换成胜率单位。全量逐手判定本循环不跑（每副约 22 秒，太贵），只对冠军输掉的局抽 5 局做判定。
6. 节点翻倍测量（用户与主控关注的上限估计）：若时间表有余量，在报告前用剩余副数跑 V5 4 万对 V5 2 万，只报 S 结论与估计 Elo；没有余量就记"未运行"。
7. 报告：一页批次摘要（每个候选的结论、副数、持锁分钟、Elo 估计；哨兵是否通过；下一循环 k）。完成后提交、补格式 R 回执、停票。

主控裁定 5（用户新规 2026-12-13：锻炉此后以 60 分钟循环为常设机制，下一步方向由循环结果决定；无成果的循环须拉出分析，重新识别并评审方向。请原文追加到 docs/TICKET_FG.md 的"裁定"节；不改裁定 4 的时间表与预算）：

1. 循环判定（批次报告自动给出，并写入循环 JSONL 记录的 `cycle_verdict` 字段，取值 invalid / empty / productive）：
   - invalid（无效）：哨兵任一项不通过，或构建、哨兵、快筛任一步被截断。本循环全部结论作废，不计入跨循环 C 段累积。
   - empty（无成果）：哨兵通过、无截断，但没有候选在 S 段接受 H1，跨循环 C 段也没有新的接受。拒绝与不定不算成果，但照常作为阴性入 JSONL。
   - productive（有成果）：至少一个候选 S 接受或 C 接受。
2. invalid 或 empty 时，报告附"空循环分析包"（docs/REPORTS/fg-forge.md 中一节，数字另存 data/derived/forge/；只报计数、比率与哈希，不含布局内容），供主控评审方向：
   a. 每个候选的 LLR 轨迹（每 10 副一点）、Elo 估计与区间、停止原因；
   b. 机制触发计数，用来区分"没触发 / 触发但无效 / 触发但太贵"：G3 证明器调用次数、证出次数、占搜索时间比；G4 延伸次数、每着平均延伸节点；G8 判和时钟生效的局数与着数；G2 同时间档每秒节点数对冠军的比；四者同节点档的平均搜索深度；
   c. 冠军（V5）败局与和局按结束方式（夺旗、无子可走、71 手判和）和阶段（config 中 phase_ends 分段）的计数；
   d. 冠军与各候选在问题库上的通过率差；
   e. 抽判 5 局的失分着按裁判标签分类计数；
   f. 哨兵各项的实测值（A/A 的 LLR、已知效应的 Elo 估计与停止副数）。
   触发计数须为廉价计数器，不得使循环超出 60 分钟；若某项来不及实现，报告中写"未实现"及原因，不得省略该项。
3. 本票只跑一个循环。循环结束照常提交、补格式 R 回执、停票；下一循环的候选与 k 由主控按分析包另行裁定，工人不得自行开下一循环。

主控裁定 6（FG 第 2 个循环；请原文追加到 docs/TICKET_FG.md 的"裁定"节）：循环 1 判定 productive，采纳。规模按判定所需，60 分钟是上限不是目标。
1. G2 收口走"等价通道"：200 个库局面根上 G2 与 V5 逐着、逐估值相同（首个不同即败），并报每秒节点比；通过即接受 G2，冠军升为 V5.1（V5＋G2），同时间 Elo 由哨兵倍节点曲线换算并与 S 段 +79.1 并列报告。C 段不再续跑（保留 90 副记录）。不通过则 G2 降回候选、续 C 段。
2. 对局台改为流式派对：去掉批次栅栏，任一进程空闲即领下一对；按对完成即更新 LLR。先用哨兵（A/A 10 副、2 万对 1 万 20 副）在新旧两种派法下各跑一次，报进程忙碌占比与每副耗时；结果须与旧派法同分布（同种子逐局相同）。
3. 进对局台门槛（新）：候选先在 200 根上报触发率（改着比例）与节点代价；改着为 0 或每秒节点降幅 >30% 且无提速理由者不进对局台，记"未进台"并附数据。
4. 候选（均对冠军 V5.1）：G1 零分配走子与增量更新（等价通道，只报节点比与换算 Elo）；剖析驱动热点优化（先跑剖析，取前三热点，各走等价通道）；G5 主变搜索＋渴望窗口、G6 碰撞表交换剪枝（过门槛后进 S 段）。G7、G9 本循环不做（G7 待校准方案，G9 待用户批准）。
5. 预筛验证（B3，约 5 分钟）：问题库对已知强弱序的棋手（V5 5k/10k/20k/40k、V4、v3）打分，须随节点单调上升；不单调即记阴性、不作预筛。
6. 哨兵照旧；k 按实测重算（你给的 6 可用）。完成后补格式 R 回执、提交、停票；不得自行续开下一循环。

Controller ruling 7 (FG cycle 3; append verbatim to docs/TICKET_FG.md under the rulings section). Cycle 2 verdict productive, accepted; V5.1 (V5 + G2) is the forge champion. B3 negative accepted: the hit-rate prefilter is dropped. Size every step to the decision it needs; 60 minutes is a ceiling.
1. Confirm G6: stage C (0/+20, alpha=beta=0.05) from seed 304001 against V5.1, cap 300 deals. Report the equal-time result too (G6 costs ~6% nps). If C accepts, promote V5.2 = V5.1 + G6.
2. Speed pack by equivalence: combine G1 (zero-allocation move generation), capture generation and leaf evaluation into one variant; promote it by the equivalence lane (200 roots identical moves and every leaf value identical, plus nps ratio) on top of the current champion. Then profile again and report the top three hotspots of the new champion.
3. Settle the time-equalisation slope: finish the 40k-vs-20k doubling run on the current champion (S stage, cap 150 deals), so equal-time conversions stop depending on extrapolation. Report the two-segment curve.
4. G9 minimal (policy-guided narrowing): fit a small logistic move-ordering policy on positions from the champion's own self-play (features: move type, capture, mover and target rank classes, railway, distance to enemy flags; train/test split by deal), and use it only to reduce the search depth of quiet moves outside the policy's top-k at depth >= 3 (no hard pruning). Entry gate first (change rate and node cost on 200 roots), then S stage against the champion at equal nodes.
5. Explorer facts: write data/derived/forge/facts.md at the end of each cycle (champion, nps, depth, doubling curve, accepted and rejected candidates with Elo and reasons, top problem categories with replayable positions). No layouts or records in it, only aggregates and identifiers.
6. Sentinels as before; k = 6. Then a Format R receipt, commit, stop; do not start cycle 4 yourself.

Controller ruling 8 (FG cycle 4; append verbatim to docs/TICKET_FG.md under the rulings section). Cycle 3 verdict empty, accepted; retrospective and direction review: docs/REPORTS/fg-cycle3-empty-retro.md on main. Champion v51pack. Size every step to its decision; 60 minutes is a ceiling.
1. Flag-loss diagnosis first (no new games): from the champion's lost games in rv2-hour1..3 (and fresh champion-vs-V4 games only if fewer than 40 flag losses exist), for each flag capture find the earliest move where the losing team could still have prevented it (deeper search from that team's side), and classify the missed threat: one-move hit already visible; two-move team threat (one enemy seat removes a blocker, the other captures next); engineer through a mine shell; bomb on a shell defender; railway arrival from far; other. Report counts, moves-before-capture distribution and 3 replayable examples per class.
2. New candidates from the diagnosis only (at most two), each targeting the largest classes, e.g. a flag-shell integrity term or a two-move team threat term in evaluation or quiescence. Each must state its target class and the trigger rate in the champion's flag losses, then pass the entry gate (change rate and node cost on 200 roots) before a screen. Report screen estimates as biased until confirmed.
3. G7, outcome-fitted evaluation weights: continuous phase interpolation (mg/eg blend), L2 shrinkage toward current weights, 4-8 quiet positions per game, self-play games mixing node budgets (5k to 40k) and small opening randomisation; train/test split by deal; then the entry gate and a screen against the champion.
4. Sentinels as before; write facts.md; Format R receipt including the diagnosis tables; commit and stop. Do not start cycle 5. Do not change core/: a separate ticket (CS1) speeds up the core move function in parallel; keep using core as it is on your branch.

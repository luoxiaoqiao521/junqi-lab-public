# 票 RV2 `rv2-rules`：规则档第 2 版（司令阵亡亮旗、无碰撞 71 手判和）＋"引擎允许而棋谱从未出现"的走法类型普查（票书格式 2）

用户裁定（2026-12-12）：司令阵亡即亮旗；无进展计数上限改为 71；按走法类型统计"本引擎允许、但外部棋谱 654,829 手中从未出现"的类型（如非工兵经弧线拐弯），找出规则可能过宽之处。依据是外部 QQ 格式棋谱复核：10,840 个司令阵亡座位均亮出实际旗位；185 个和局结束码中 42 局最后连续 71 个走棋动作未碰撞。本票新增第 2 版规则档并逐局核对，不改任何现有规则档与缺省入口（切换缺省另票，待 V5 票合并后做）；不宣称与 QQ 完全一致。

## 依据

- 原生打印 外部棋谱复核结论（亮旗、和局 71 手、炸弹撞旗与撞雷同消、工兵排雷）：`docs/REPORTS/audit-true-and-decoy-hq.md`；来源包 SHA-256 78110a6d…（同文第 5 行）。
- 原生打印 现有规则档的全部调用方（本票不改其中任何一处）：`build/dispatch/rv2-callers.txt`。
- 亮旗与判和均为配置项，核心按配置执行：读亮旗「pick(kv, "marshal_death.reveal_flag", "true", "false", r.marshal_reveals_flag, err) &&」：`core/rules.cpp:81`；读判和上限「number(kv, "draw.no_progress.limit", 0, r.no_progress_limit, err) &&」：`core/rules.cpp:83`。
- 司令阵亡亮旗的执行点「if (st.rank_of[id] == Marshal && rules.marshal_reveals_flag && !st.flag_revealed[seat]) {」：`core/state.cpp:71`；判和条件「const bool draw = rules.no_progress_limit > 0 && st.no_progress >= rules.no_progress_limit;」：`core/state.cpp:171`。
- 现行第一阶段规则档取值：不亮旗「"marshal_death.reveal_flag": false,」：`config/ruleset-selfplay-cw.json:33`；上限 70「"draw.no_progress.limit": 70,」：`config/ruleset-selfplay-cw.json:35`；碰撞清零「"draw.no_progress.reset_on": "collision",」：`config/ruleset-selfplay-cw.json:37`。
- 本地 QQ 档案逐手复核器已在计数器为 70 时记录下一手是否碰撞「const bool boundary=review.state.no_progress==70;」：`tests/chain_h_archive.cpp:23`。
- 已知差异表把亮旗列为待验证「|D01|司令亮旗实验false，JJ等参考资料true|保持QQ待验证；变更需新规则版本及回归|」：`docs/DIFFS.md:7`。

## 待测

- 判和计步起点：第 2 版（上限 71）重放 42 局和局时，是否恰在棋谱的和局事件处判和、且无一局更早判和；另查全部棋谱中有无"连续 71 手未碰撞仍继续"的局面。任何一条不符即停回主控（说明计步起点或单位与假设不同）。
- 本地档案（`tests/chain_h_archive.cpp` 所用来源）与外部包的司令阵亡、和局计数各是多少：第 0 步测；本地档案只报聚合数。
- 弧线与中央九宫在本引擎中是否属于非工兵可直行的"线"：第 0 步读 `core/board.cpp` 定，决定 T4、T5 的判别方法，写进回执。

## 设计选择

- 新增两个规则档，不改旧档：`config/ruleset-selfplay-cw-v2.json`（由 `config/ruleset-selfplay-cw.json` 复制，`id` 改为 `four-dark-selfplay-elimination-2`）与 `config/ruleset-cw-v2.json`（由 `config/ruleset-cw.json` 复制，`id` 加 `-v2`）；只改两项：`marshal_death.reveal_flag` 为 true、`draw.no_progress.limit` 为 71；`evidence` 写明"用户裁定 2026-12-12，外部 QQ 格式棋谱佐证（10,840／10,840 亮旗；42 局 71 手），未经 QQ 实测"；炸弹撞旗、撞雷两项证据状态改为"外部棋谱佐证（18 次、94 次同消），未经 QQ 实测"，取值不变。
- 外部包：重新下载到新建空目录 `build/ext/teaonly/`，核 SHA-256 78110a6d…，记版本、来源与哈希；只作数据读取，不执行包内任何脚本；Python 读取一律 `-I`。棋谱原文、用户名、账号不得写入日志、回执或对话，只报计数、哈希与匿名例子（棋谱内容哈希前 16 位＋手序号）。
- 规则判定一律用 C++ 规则核心（不在 Python 复写规则）。
- 走法类型（每个类型定义唯一、互不依赖估值）：T1 公路一步；T2 铁路直行 1 格；T3 非工兵铁路直行 ≥2 格；T4 非工兵路径含弧线段；T5 非工兵路径穿过中央九宫；T6 工兵铁路路径含 ≥1 次转向；T7 工兵路径含弧线段；T8 工兵路径穿过中央九宫；T9 进入行营；T10 离开行营；T11 进入大本营；T12 吃子／碰撞（按出发方式：公路、铁路）；T13 进入同队区域；T14 进入敌方区域。一个着可属多个类型。
- 普查口径：在每个棋谱决策局面，对行棋席用本引擎生成全部合法着，按类型记"可用局面数"（该局面至少有一个该类型合法着）、"可用着数"与"实走数"。可用局面 ≥1,000 而实走 0 的类型标"可能过宽"；实走占比低于该类型可用着占比的 1% 标"罕用"；各附 3 个匿名局面例子。只报统计，不改规则；结论交主控与用户裁定。

## 约束

- 红线 6：未确认规则标 pending，不宣称与 QQ 完全一致；实验取值配置化，缺值拒绝启动。
- 红线 2、3、8：不运行勇芳军棋迷程序；`data/raw/`、`third_party/` 只读且本票不写；人谱与外部棋谱内容不出本机、不进日志与上下文。
- 规则核心唯一：不改 `core/`；不改任何现有规则档、观察配置与缺省入口；黄金日志、C1 逐字节不变。
- 与并行票互斥：不碰 `sim/`、`tests/ev`、`tests/forge`、`config/v5-search.json`、`config/forge.json`。

## 做什么

0. 核依据与待测（下载核哈希、计步起点、弧线与九宫的判别、本地档案计数），一次列全冲突。
1. 新增两个第 2 版规则档；规则单元测试：第 2 版下 70 手不判和、71 手判和、碰撞清零；司令被吃、被炸、同级兑子三种阵亡都置亮旗位，四暗观察里该旗对全体可见；第 1 版行为不变。
2. 棋谱回归：第 2 版重放外部包与本地档案，司令阵亡亮旗逐事件与棋谱旗位一致；42 局和局恰在棋谱事件处判和；无更早判和；报"连续 71 手未碰撞仍继续"的局数（应为 0）。
3. 走法类型普查（`tests/rv2/`），输出表与匿名例子。
4. 更新 `docs/DIFFS.md`（D01 改为"第 2 版已改，第 1 版保留"，新增 D07 判和 71）、`docs/RULESET_DRAFT.md`（现役档指向第 2 版文件、旧档标历史）、`docs/REPORTS/qq_pc_rule_evidence.md`（证据状态）。

## 验收（预登记）

1. 单元测试全部通过；第 1 版规则档与全部缺省入口逐字节不变，黄金日志与 C1 不变。
2. 棋谱回归：亮旗逐事件一致（外部包 10,840 个，及本地档案全部）；42 局和局处判和一致、零局更早判和、"71 手后仍继续"为 0；任一不符则停票。
3. 普查表完整（14 类 × 两个来源），"可能过宽"与"罕用"类各附 3 例。
4. 带票 Fast 与全量检查退出 0；未通过须写复盘。

## 结构变化（行为票）

- 关键席：亮旗只涉阵亡司令所属席，对全体公开（含搭档与敌席）；判和计数对全体共用。
- 碰撞／吃子／亮旗：炸弹炸司令、同级兑子、被吃三种阵亡都触发亮旗；碰撞清零计数，第 71 手无碰撞判和。
- 缓存冷／热：规则档按文件读取，不涉缓存；第 1 版与第 2 版并存，按日志头部规则哈希区分。

## 门的盲区

- 棋谱回归：能抓到亮旗与判和取值、计步起点错误；抓不到棋谱里从未出现的边界（如同一手内亮旗与判和同时触发）。
- 普查：能指出"允许而从未用"的类型；抓不到"QQ 允许而本引擎禁止"的类型（棋谱全部合法，只能证明不过严于已走的着），也不能证明"从未用"即"不合法"。

## 范围

`config/ruleset-selfplay-cw-v2.json`、`config/ruleset-cw-v2.json`、`tests/rv2`、`tests/verify/rv2-rules.py`、`tools/build_targets/rv2_audit.target`、`docs/DIFFS.md`、`docs/RULESET_DRAFT.md`、`docs/REPORTS/qq_pc_rule_evidence.md`、`docs/TICKET_RV2.md`、`docs/REPORTS/rv2-rules.md`、`ops/tasks/rv2-rules.json`。
重算经 `python tools/cpu_lock.py -- <命令>`，按 ≤20 分钟分块；外部包放 `build/ext/teaonly/`（不入库）。

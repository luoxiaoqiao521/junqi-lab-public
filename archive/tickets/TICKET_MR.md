# 票 MR `mr-move-review`：复盘体检——v3 移植的失误分类与扣分排行（票书格式 2）

用户 2026-12-11：仿照象棋复盘，把对局中的思路错误按类型归类、统计，逐类找解决办法并跟踪状态，发现一类改一类。本票只做测量：给 v3 移植的决策打分级、贴类型标签、按类型统计扣分，产出"失误地图"。不改棋手。

## 依据

- 分歧点评估器以独立可执行复用裁判协议「// Reuse the exact RT referee protocol and scorer in this standalone test executable.」：`tests/rt/continuation.cpp:1`。
- 原生 v3 续局下评估器的精度与耗时「15 分钟可粗筛较大信号，距 2pp 明确标准差 0.38pp，按实测需约 24 分钟和 42 个独立新布局。」：`archive/reports/nb-native-baseline.md:7`。
- v3 移植会话的预算参数固定为 1000「players_[seat]=make_private_session({seat,rules,order,1000});」：`sim/private_player.h:19`。
- 逐着裁决须只用行动席可见信息；真值续局只可作平均标量「A per-move verdict (error card, right/wrong label, judgment gate, per-root best-move label) must be computable from the mover's observation and public history.」：`ops/constraints.json:235`。
- 现有"一手可证胜"与"失子风险"检查（体检清单候选）「inline std::optional<Move> provable_team_win(const Observation& view,const Rules& rules,const OpeningMarks* marks) {」「inline LossRisk loss_risk(State board,Move move,const Rules& rules,std::vector<Move>& replies) {」：`sim/immediate_win.h:73`、`sim/immediate_win.h:84`。
- 四席两队，对家同队「return seat & 1;」：`core/types.h:25`。
- 顺时针档「"turn.order": "cw",」：`config/ruleset-selfplay-cw.json:25`。

## 待测

- 每个决策的分值损失的噪声：第 1 步用 50 个决策测；每个候选续局 K 次的标准误决定 K 的取值（目标：每类平均损失的 95% 半宽不超过 2 个百分点）。
- 失误率：第 1 步测；据此确定第 2 步的决策数（目标：前三类各有至少 100 个失误）。

## 设计选择

- 分级（预登记，按与最好候选相比的团队得分损失）：好着 ≤1、缓着 1～5、疑问手 5～15、败着 >15 个百分点。
- 候选：v3 的着加 v3 静态排序前 4 个其他着；每个候选从该决策点续完全局，两边共用随机数，续局全用原生 v3 移植；"最好候选"用新抽的续局重评一次（避免挑最走运的那个）。
- 标签：走法类型（碰暗子、吃明子、夺旗相关、防守、静着）、对局阶段（每 50 手一段）、走子军衔档、本方旗是否受威胁、决定性应着来自敌方下家／对家搭档／敌方上家、场上暗子数；另标三项体检（一手可证胜、走后失子风险、可证强制胜）是否会拦下该着。
- 依 C20：本票的统计在真值布局上续局，只用于按类型的平均扣分（不按真值挑根）；不给单着出"对／错"结论，不作训练标签。给用户看的单着复盘评语另票、须用行动席可见信息采样。
- 对局：v3 移植四席自对弈，两档、新种子；抽样决策点均匀分布于各阶段，不按战术性筛。

## 小规模试验

我们要的结论：v3 在哪几类局面扣分最多、每类平均扣多少、三项体检各能拦下多少。δ：类间差异 4 个百分点；"明确"＝前三类的平均扣分 95% 半宽不超过 2 个百分点。第 1 步 10 分钟内用 50 个决策定 K 与失误率；第 2 步正式扫描不超过 40 分钟锁时；达不到"明确"即如实报告还缺多少样本。

## 主控改向（2026-12-11，课程顺序）

用户重申课程顺序：先四人全明，再双明，再四暗，最后一对一（`docs/PLAN_CURRICULUM.md`）。本票改为第一阶段：四人全明（`config/observation-full.json`，顺时针 `config/ruleset-selfplay-cw.json`），被测棋手 T1（`flag-route-belief`；v3 不能下全明）。续局用原生 T1 与 `heuristic-3-all` 两种阵容分别报告；"可证强制胜"一项在全明下是精确的；去掉"暗子数"标签。C20 在全明下不构成限制（观察即全盘）。其余分级、标签、样本量与预算不变。

## 约束

须守 C12、C15、C20。真值只作平均扣分统计，不作逐着标签或门。不改 `private/`、`sim/` 与缺省棋手。人谱不进入本票。

## 做什么

1. 第 1 步：50 个决策试跑，定 K、测失误率与每决策耗时。
2. 第 2 步：正式扫描（决策数按第 1 步定），出分级分布、按标签的平均扣分与总扣分排行、三项体检的拦截数。
3. 回执给"失误地图"表（类型、出现数、失误率、平均扣分与区间、占总扣分比例、哪项体检能拦、建议的解决方向），按台账格式写出前三类为候选点。

## 验收（预登记）
1. 种子、配置、产物指纹可复现；验收脚本可由原始记录重算全部表。
2. 前三类平均扣分的 95% 半宽不超过 2 个百分点，或如实报告缺口。
3. 带票 Fast 与全量检查退出 0；黄金日志、C1 逐字节不变。未通过须写复盘。

## 结构变化
- 关键席：按决定性应着来自敌方下家、对家搭档、敌方上家分标签。
- 淘汰席、碰撞／吃子／亮旗：两档自然覆盖，分档报告。
- 缓存冷／热：不引入缓存。

## 门的盲区
- 失误地图：抓住 v3 在自对弈里的失分类型；抓不住只在对真人或对其他风格对手时才暴露的失误。
- 平均扣分：反映类型的平均代价；单个决策的分级噪声大，不单独作结论。

## 范围
`tests/mr`、`tests/verify/mr-move-review.py`、`config/mr-move-review.json`、`docs/TICKET_MR.md`、`docs/REPORTS/mr-move-review.md`、`ops/tasks/mr-move-review.json`。
重算经 `python tools/cpu_lock.py -- <命令>`；DP 的确认运行占锁时排队。

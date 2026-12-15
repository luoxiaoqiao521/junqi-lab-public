# 票 IB2 `ib2-first-response`：第一阶段（四人全明）——把已确认的"侵入后第一次应对即炸"规则移入产品（票书格式 2）

课程阶段：第一阶段，四人全明，底座 v3 移植。P18 收窄规则已在 EV 上按预登记确认：只在侵入后第一次应对时炸，分歧点 +4.07 [0.69, 7.46]、整局 +0.65 [0.24, 1.07] 个百分点／局；"第一次应对或靠近我旗"整局 +0.69 [0.24, 1.13]，两者分不开，按预登记取更简单者。该规则目前只存在于评估器（`tests/ev`）。本票把它原样移入产品的全明覆盖规则，缺省关闭；以"产品规则与评估器规则在确认种子上逐着同步"为验收，不重测棋力。

## 诊断

- 机制：新到达后排的敌方大子即将进攻；第一次应对时炸掉它，比 v3 继续吃别的子或走静着更好（v3 原着为吃别的子时 +9.48，静着时 +2.30）。之后再炸平均无益（IB 分层，`build/ib/why.txt`）。确认报告：`build/dispatch/ib2-confirm-first.md`、`build/dispatch/ib2-confirm-first-or-near.md`；可回放位置见报告中的位置表（如种子 83611010 第 118 着 0 席）。

## 依据

- 原生打印 两份确认报告：`build/dispatch/ib2-confirm-first.md`、`build/dispatch/ib2-confirm-first-or-near.md`。
- 原生打印 覆盖规则的全部调用方搜索：`build/dispatch/ib2-callers.txt`。
- 评估器中的到达记录（只记一个待应对的到达）「if (target>=0) return;」：`tests/ev/overrides.h:27`。
- 评估器取"最后一个可碰目标的合法炸弹着"「if (move.to==target && view.rank_at(move.from)==Bomb) bomb=move;」：`tests/ev/overrides.h:91`。
- v3 底座会话预算参数 1000「players[seat]=std::make_unique<v3::Player>(PrivateSessionInit{seat,rules,order,1000});」：`tests/v3m/native.h:30`。
- 四席两队，对家同队「inline int team_of(int seat) { return seat & 1; }」：`core/types.h:25`。
- 产品开关现为布尔值「return flag!=observation_config.object.end() && flag->second.boolean();」：`sim/intruder_guard.h:12`。
- 产品接入点（证明优先，其后覆盖）「if (chosen && (proof || guard)) m=full ? intruder_guard::select(observation,guard,m,proof ? full_proof_move(s,rules) : std::nullopt) :」：`sim/main.cpp:88`。
- 产品每步结算后的事件点「auto event = step(s, m, rules);」：`sim/main.cpp:93`。

## 待测

- 产品侧到达记录放在哪一层（`sim/main.cpp` 的对局循环，或规则对象自带状态）：第 0 步按代码定，写进回执。

## 设计选择

- 开关：`intruder_bomb` 接受 `true`（现有广义规则，行为不变）与 `"first"`（第一次应对规则）；缺字段或 `false` 为关。只在全明下生效；四暗不变。
- 规则与评估器逐行同义：到达记录、应对判定、取最后一个合法炸弹着的次序都照 `tests/ev/overrides.h`；把评估器的 `intruder_bomb_first` 改为调用产品函数，消除两份实现。
- 证明优先不变。

## 约束

须守 C14（规则不做非终局叶值搜索；证明优先）、C20（只用决策时观察与公开事件）、C12（冻结 Python v3 不改）。缺省选着、练习台（四暗）、黄金日志、C1 逐字节不变。不改 `private/`。

## 做什么

0. 核依据；读 `tests/ev`、`sim/intruder_guard.h`、`sim/main.cpp`、`docs/EVALUATOR.md`。
1. 产品实现与开关；构造局面测试（到达后第一次应对出手、第二次不出手、对方区域不出手、证明优先）。
2. 同步验收：在 `config/ev-confirm-ib-first.json` 的分歧与整局种子段前 400 个布局上，评估器改用产品函数后的记录与确认运行的记录逐条相同。
3. 开关关闭与 `true` 档逐着不变（全明、四暗各 5 局；IB 的 `true` 档 160 局整局记录）。

## 验收（预登记）
1. 同步验收逐条相同；开关关闭与 `true` 档逐着不变。
2. 带票 Fast 与全量检查退出 0；未通过须写复盘。

## 结构变化
- 关键席：到达者属哪个敌席、应对者为本席或对家，规则对两种都出手（与评估器同）。
- 淘汰席、碰撞／吃子／亮旗：炸弹与目标同消；不亮旗档。
- 缓存冷／热：只有一个待应对到达的状态，不引入缓存。

## 门的盲区
- 不重测棋力；棋力证据来自 EV 确认，本票只保证产品与被确认的规则同步。
- 只覆盖全明顺时针档。

## 范围
`sim/intruder_guard.h`、`sim/main.cpp`、`tests/ev`、`tests/verify/ib2-first-response.py`、`config/ib2-first-response.json`、`docs/EVALUATOR.md`、`docs/TICKET_IB2.md`、`docs/REPORTS/ib2-first-response.md`、`ops/tasks/ib2-first-response.json`。
重算经 `python tools/cpu_lock.py -- <命令>`。

# 票 VF `vf-v3-full`：第一阶段（四人全明）——v3 移植能否作全明的决策核心（票书格式 2）

课程阶段：第一阶段，四人全明。并行会话的交接（`docs/REPORTS/keystone-handover-20261211.md`）指出关键在"统一、可验证的决策核心"（信念 → 评估 → 有针对的前瞻 → 选着），v3 移植已有这条管道的骨架；用户定的课程顺序是先全明。全明下信念退化为确定，若 v3 移植能在全明下走（全部军衔可见），它就可以成为第一阶段的底座，第一阶段在其上改评估与前瞻，后续阶段在同一核心上加信念。本票只做可行性与强弱测量。

## 依据

- 私有棋手只允许四暗「throw std::invalid_argument("v3-native requires a private build and four-dark observations");」：`sim/private_player.h:16`；会话预算参数固定为 1000「players_[seat]=make_private_session({seat,rules,order,1000});」：`sim/private_player.h:19`。
- 全明入口设定可见性「if (command=="simulate-full") visibility=jq::IdentityVisibility::AllIdentities;」：`sim/main.cpp:479`。
- 交接结论：T1 的思考几乎全在零步静态打分里；v3 用统一子力单位，并「对每个候选做一步应着推演」：`docs/REPORTS/keystone-handover-20261211.md:13`。
- MR 全明失误地图：T1 失分 55.6% 在明子接触、43.5% 在静着（原生打印 回执 `archive/reports/mr-move-review.md`）。
- 四席两队，对家同队「return seat & 1;」：`core/types.h:25`。
- 顺时针档「"turn.order": "cw",」：`config/ruleset-selfplay-cw.json:25`。

## 待测

- v3 移植收到"全部军衔可见"的观察时能否正常对局（不同步、不回退、不报错）：第 1 步测；若需改移植内部逻辑才能走，停回主控（本票只允许改准入与传参）。
- 全明下 v3 移植对 T1 的强弱：第 2 步测。

## 设计选择

- 只放宽准入：`PrivatePlayers` 接受"四暗"与"全部身份可见"两种模式；移植内部不改，若其因观察形式不同而失败，记录原因并停。
- 强弱测量用整局配对：被测席 v3 移植或 T1，另三席同为 T1（阵容一）与同为 `heuristic-3-all`（阵容二），顺时针全明，新布局，四席轮换；另报分歧点评估器在两阵容下的每次改着收益。
- 若 v3 移植在全明下明确强于 T1：主控裁定第一阶段底座改为 v3 移植，P11（交换估值）、FV 的证明钩子、后续评估改进都接在 v3 核心上；否则保持 T1。

## 小规模试验

我们要的结论：全明下 v3 移植是否明确强于 T1、强多少。δ=4 个百分点；"明确"＝整局配对差的 95% 区间不跨 0，或整体落在 ±δ/2 内。第 1 步 10 分钟内跑 8 局冒烟确认可走；第 2 步整局配对不超过 30 分钟锁时（规模按第 1 步方差估计，至少 80 块）。

## 约束

须守 C12（冻结 v3 不改；本票只放宽移植的准入）、C15、C20（全明下观察即全盘）。缺省棋手与练习台不变；黄金日志、C1 逐字节不变。

## 做什么

1. `PrivatePlayers` 与 `sim/main.cpp` 传入可见性模式，允许全明；8 局全明冒烟。
2. 整局配对（两阵容）与分歧点评估。
3. 回执写台账格式（P13），给出建议：第一阶段底座用 v3 移植还是 T1。

## 验收（预登记）
1. 全明冒烟 8/8 局正常结束，无同步回退；四暗下移植逐着不变（新种子 10 局与 Python v3 一致）。
2. 整局配对与分歧点结果明确，或如实报告缺口。
3. 带票 Fast 与全量检查退出 0。未通过须写复盘。

## 结构变化
- 关键席：整局配对四席轮换，被测席依次为每一席；搭档在全明下可见。
- 淘汰席、碰撞／吃子／亮旗：全明下碰撞确定；不亮旗档。
- 缓存冷／热：不引入缓存。

## 门的盲区
- 整局配对：抓住 v3 核心在全明下的整体强弱；抓不住各部件（应着推演、子力单位）各自的贡献。
- 冒烟：证明能走；不证明 v3 的信念部件在全明下没有残余影响。

## 范围
`sim/private_player.h`、`sim/main.cpp`（只传可见性模式）、`tests/vf`、`tests/verify/vf-v3-full.py`、`config/vf-v3-full.json`、`docs/TICKET_VF.md`、`docs/REPORTS/vf-v3-full.md`、`ops/tasks/vf-v3-full.json`。
重算经 `python tools/cpu_lock.py -- <命令>`。

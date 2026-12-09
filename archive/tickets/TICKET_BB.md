# 票 BB `behaviour-likelihood`：读子——用公开行为提高"哪一个是大子"的辨识

背景只读：`docs/REPORTS/k2-diagnosis.md`、`docs/REPORTS/k1-seat-posterior.md`、`docs/COMPLEXITY_RULES.md`。

## 依据（主控已核对代码；不符即停）
- K2 诊断：K1 只改基准率不改辨识，席内 top-1 与跨席挑大子均跨零；人谱主动炸大子实得 53.5%，而公开后验仅 15.6%。缺口推断为行为信息。
- 接入点：`belief/seat_posterior.h` 的 `seat_posterior(view,marks,seat,prior)` 以 `local_prior(prior,marks.origin[node],…)` 填 `independent` 行（约第 249 行），再做席内联合。
  `belief/evidence.h` 的 `OpeningMarks` 只记 moved／origin／removed，没有逐子行为史。

## 做什么
1. `belief/` 新增逐子公开行为记录（只由公开事件更新：走子距离与次数、铁路使用、接触次数与公开结果、向敌旗推进、被威胁后的去留、是否长期不动等；特征自定，须全部可由 `Observation` 历史得到）。
2. 行为似然 P(特征|军衔)：在人谱上按布局族留出拟合（简单可解释模型优先，如分桶频率表或朴素贝叶斯；参数冻结后再评测，不得按评测结果调）。乘入 `independent` 行后再做 K1 联合。
3. 不改选着、不改 strategy／sim 现役行为。

## 验收（预登记）
- **主门槛**：沿用 `tests/k2_diag.py` 的"跨席挑大子"命中率，(联合+行为) − 联合，人谱留出折上 95% 区间在 0 以上。T1 只报告不设门（对手是 v3，行为分布不同）。
- 辅：一对多 Brier 总和不变差；席内司令／军长／炸弹 top-1 报告；K1 verify 逐字节不变。
- 换隐藏真值 16/16 含阳性对照；冻结门禁 11/11；四席后验 P99 增量报告（目标 ≤1 ms）；全量 check 带票退出 0。
- 不过门就停：说明公开行为不足以解释高手辨识力，汇报即可，不得调参救门。

## 纪律
- 重算力运行（全量 check、批量重演、拟合）一律 `python tools/cpu_lock.py -- <命令>`，与其他工人串行。
- 人谱原谱、昵称、文件名不进日志、回执与对话；只出聚合。

## 拟合方案（评分前锁定）
- 假设：公开活动与交战记录能区分同一后验下的暗子。对照解释是这些记录主要重复槽位与硬证据，或提供的信号不足以跨席挑大子。
- 固定四个 K2 检查点。每个检查点独立拟合三个分桶频率，分别是移动 0／1／2–3／4+ 次（移动过的桶按是否走过跨多段铁路细分）、主动胜 0／1／2+ 次和防守胜 0／1／2+ 次。每桶加一平滑，三项概率相乘。
- 人谱布局族按族编号模 5 留出。各折用其余四折拟合且只评留出族。T1 用全人谱拟合的表；六套权重整体封印后再评分。保留 K2 的目标条件、顺序、平局规则和 2,000 次布局族 bootstrap；不增对局。
- 棘轮增量来自公开行为特征及 K1 可选加权入口。共享 CPU 锁沿用主控登记的既有增量。

## 范围
允许：`belief/`、`tests/`、`tools/build_targets/bb_*.target`、`docs/REPORTS/`、`docs/TICKET_BB.md`、`ops/tasks/bb-behaviour-likelihood.json`。禁止其余。
回执 `docs/REPORTS/bb-behaviour-likelihood.md`，格式 R。

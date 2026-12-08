# 串行续跑现役入口

## 冻结基线和数据边界

- 四暗棋力标尺为冻结 `grandmaster_v3.py`，SHA-256 前缀 `3a6bf250`。日常练习沿用既有发布棋手。
- R768 的 11 个确认桌永久封存。开发真阵 9 桌按 8 个布局族聚类。种子 915601–915624 为跨轮共用的 24 个开发布局族。
- [第 516–921 轮原文与链接](../docs/REPORTS/continue-archive-r516-r921.md) · [Wave 6 结果与回执](../docs/REPORTS/wave6-pure-and-v6.md)

## 已验证资产

- 冻结 M1 组合（5752169）在原受控桌提高团队得分。亮旗与陌生搭档另表评估。
- 2,881 参数紧凑价值塔（2cace84）在 32 个独立族通过预测门槛；接入选着须另验。
- OmissionLedger 在既有单撤回及根局面有实选证据。整局收益依规则、搭档和布局族复验。
- 四暗桌使用有公开历史、库存约束和护旗机制的 v3_balanced、v3_fortress、route_race_gcc。

## 已否证或触发回退的配置

- 未静止的一层价值叶覆盖导致频繁改着，须证明叶节点净收益再重开。
- 全局线性 SPSA 残差未稳定改善 v3，重开须有可定位的分项贡献。
- 四张离散暗盘的生成棋手难以覆盖碰撞结果，重开须验证支持集覆盖。
- 用原始 Shannon 熵奖励排长试探，在亮旗竞速中误伤优着。
- CombinedArms 固定扣分压住了可行的主动进攻和回防。
- 搭档意图 +2.0 造成同模型双席重复集火。
- 空旗口敌方入侵按 0.80 折扣，提前低估威胁。
- 亮旗走廊软惩罚 −51.8 未经标定，已出现亮旗胜局改着。
- flag-route、heuristic-3 等无记忆四暗桌不参与棋力排名或训练。专门声明的旧版诊断单列。

[Wave 7 整局及两圈接管回执](../docs/REPORTS/wave7-atomic-and-hygiene.md)

## 现役入口

[Wave 8 真阵几何、已知雷选着与原生复盘](../docs/REPORTS/wave8-real-geometry.md)

[Wave 9 同根入营反例、位置修正与 v7 完整对局](../docs/REPORTS/wave9-poststate.md)

[Wave 10 四暗 264 局、候选判定和原生复盘](../docs/REPORTS/wave10-prompt.md) · [下一票的信念与策略价值小试设计](../docs/REPORTS/ataraxos-lite-blueprint.md)

[11A 搜索与两代交接回执](../docs/REPORTS/wave11a.md) · [Step A 同根双续法与对 v3 摸底](../docs/REPORTS/step-a-draw-and-v3.md) · [B0 冻结 M1 对 v3 与历史棋手清册](../docs/REPORTS/b0-frozen-m1.md)。Gen0 封存为管道回归夹具。B0 已结束，B1 父代与 B2 旁路分别待定。

## 现役状态（2026-12-07）

已合并至 OPS1：C1–C5b、P0-3／3b／3c、T0（面板功效）、T1（实时信念）、T2a（蒸馏 v3，负结果）、OPS1（每票任务文件与验证命令）。
链 H 停在 H2（[H1](../docs/REPORTS/chain-h-h1.md)、[H2](../docs/REPORTS/chain-h-h2.md)）。B1（[B1-1](../docs/REPORTS/b1-bomb-value-b1-1.md)、[B1-2](../docs/REPORTS/b1-bomb-value-b1-2.md)）已合并为研究记录：人谱系数使出炸率 39.75%→2.23%，目标质量 −4.61→−0.99pp 未转正，队分跨零，不晋升。教程拆解已合并（[技法](../docs/REPORTS/tutorial-techniques.md)）。
K1 余子联合后验已合并（[回执](../docs/REPORTS/k1-seat-posterior.md)）：整体对数损失两来源均改善，收益集中在司令、地雷、炸弹，其余军衔变差。R1 已合并（[回执](../docs/REPORTS/r1-retire-failed-candidates.md)）：两名未晋升候选只留 archive 标签。[K2 诊断](../docs/REPORTS/k2-diagnosis.md)：K1 只改基准率不改辨识。D2、BB（跨席挑大子 +7.47pp）、TS 战术搜索、E0 竞技场已合并。**用户裁定：判断台为主尺子，搜索棋手为下一跳级点，v3 面板只用于晋升。J1 作业运行器与判断台已合并（[回执](../docs/REPORTS/j1-judgment-bench.md)）。暂停交接见 [handoff-20261209](../docs/REPORTS/handoff-20261209.md)：LAD、PB 已通过待合并；INV、FAST 暂停；下一票 W1b。**（[票](../docs/TICKET_J2.md)）；L1 学习改为学搜索标签，在同一运行器下跑。写法与复杂度见 [COMPLEXITY_RULES](../docs/COMPLEXITY_RULES.md)。v3 只作冻结对照。排期见 [BACKLOG](../docs/BACKLOG.md)。QQ 兼容性仍 pending。

<!-- junqi-next: END -->

# 提议：人类高手原则为何在算法里变成不利扩张，以及代码层的滚雪球路线（送主干审）

提议者：会话 junqi-lab-af（用户 2026-12-21 要求整理后送主干审）。与 Gemini（antigravity-full c98ea9f0）商议两轮；
原始材料 `build/consult/expert-heuristics-1221/`（brief、round1c、round2、synthesis）。标 [核] 者已在代码／检查点核实，
标 [G] 者出自 Gemini、未核。

## 1. 结论

人类的"算得失、借优势、吃大子、控盘面"是**带隐含前提的条件策略**，配的是弱优化者（只看几条正常着法就停）和人类对手。
把它写成无条件的标量交给强优化者，优化者恰好挑出标量最错的地方：
- 优化者诅咒：被选中的攻击上信念低估危险（VAL1：p(炸弹)≥0.15 档信 0.19、实 0.41；未选候选校准良好）。
- 子力只计吃到的，不计暴露的：MD1 决定性跌落 49% 是顶级子被胜方猎杀（炸弹 36%）；诱炸者对旧冠军 0.607。
- 固定代理是**反雪球**的：优化越强，越钻代理的误差。手写策略项在阶梯上全部 ≈0 或为负；手写引擎 HV11 对 DJ 纯策略 0.020。

## 2. 新发现：这套算账今天仍在 HV16 的奖励里 [核]

- gen18118 与 djt4／HV15／HV16 的检查点 config：`terminal_material 1.0`、`headquarters_material 0.0`、
  `quiet_draw_penalty 0.5`（basis **opponent-pieces**：和棋按对家剩余子力扣分 → 第二个"去吃对方"的压力）、
  `length_penalty 0.4`。子力表 `rewards.FOUR_DARK_PIECE_WORTH`：司令 9、军长 8、师长 7、炸弹 7、地雷 5，全队 228。
- `ataraxos_returns`：R_t = c·ΔM_t + 0.5·(V_{t+1} + R_{t+1})，价值目标是纯胜和负。展开后子力部分为
  **c·(ΔM_t + ½ΔM_{t+1} + ¼ΔM_{t+2} + …)，无基线、每个本席决策打对折**，不是伸缩和（我原先说伸缩，Gemini 指出，
  合成数据验证：+7 后 −9 → 7 − 4.5 = 2.5）。例：现在吃师长 +7，两手后丢司令 −9：7 − ¼·9 > 0，训练仍记为好着。
  司令换炸弹只记 −2/228。
- DJ 作者在文档字符串里写明：λ=0.5 使"终局的分隔几十步就什么都不剩"，所以加子力记账来补——
  这正是"人类算得失"被接进算法的位置：**信用视野太短 → 用固定子力表补稠密奖励 → 表只计吃子、不计暴露、低估顶级子**。
- DJ 自己在搜索端的子力过滤／加权未检出稳定收益（过滤 −17 Elo，区间 [−70,+35]）[核]。
- 反证（效果可能不大）：HV16 纯胜负价值头上的规则世界搜索只多 +17 Elo（0.525±0.014）；若子力贿赂造成价值头看得见的大错，
  一步搜索应收回更多（network_kl 0.05 会压住大改着）。所以先量再训。

## 3. 候选与探针（按顺序；效果均为推测、未校准）

| 号 | 类 | 项 | 预期效果（来源） | 所需 | 成本 | 门 |
|---|---|---|---|---|---|---|
| A | 探针（为 M） | 优势审计：HV16 一批生产配置 rollout，拆 A = A_out + A_mat，报翻号率、翻号行 MC 超额、训练行重合、罚分触发率 | 决定 M 做不做 | — | GPU 约 5 分钟，0 训练 | 训练行大子行翻号 <3% → 跳过 M；≥10% 且翻号行 MC 超额 <0 → 做 M；之间 → M 降序 |
| M | 候选（学得策略·奖励） | HV16 续训 `--terminal-material 0`（单变量），沿用 HV16 的冷却＋汤配方 | +5…+25 Elo（我）；+10…+35（G） | ≥0.53 对 HV16 | 约 6 GPU 小时＋筛选／确认 | 200 副筛选 ≥0.53 → 450 副确认 |
| E | 探针→候选（雪球） | 剥削者：从 HV16 热启动，只对冻结 HV16（贪心）训练，纯胜负奖励 | HV16 可剥削度 | 剥削者 ≥0.55 | 约 4–5 GPU 小时 | ≥0.55 → L |
| L | 候选（雪球） | 联赛加固：50% 自对弈＋HV16＋剥削者池（按 PFSP 加权），冷却＋汤 | +15…+35/代（s16 合成）；+30…+60（G，偏乐观） | ≥0.53 对 HV16 且对剥削者 ≥0.52 | 约 10–12 GPU 小时 | 450 副 |
| B | 探针（信念） | 在 HV16 自对弈上训信念 → SearchPolicy(HV16, B) 对 HV16 贪心 | 唯一通向真世界 0.965 的路 | ≥0.56 / 200 副 | 6–8 GPU 小时 | 通过概率我估 15–20%（v4 在我方对局 IG≈0、BD1 早期炸弹公开信息已尽），G 估 30–40% |

不做／延后：重定价子力表 M2（仍打对折、与状态无关，拒）；蒸馏规则世界搜索（80 倍算力换 +17，不成雪球）；
特权评论家（在 0.75 |A| 分位过滤下有偏，G 第二轮撤回其第一轮"无偏"说法）；改 λ（M 之后的第二变量）；
quiet-draw basis 改回 collisions（M 之后另臂）。

专家知识只从这些口进入：剥削者／对手池、起始局面、对真值的辅助预测目标、评测面板；**不进奖励、不做永久剪枝**。

## 4. 代码形式（审过后怎么落地）

- **A 已写好**：`tests/p3b/adv_audit.py`（collect：以 `tools/s16.py` 的 COMMON 参数热启动，替换 `optimize` 只存第一批 rollout；
  analyze：用 DJ 自己的 `ataraxos_returns` 以 terminal_material 1/0 各算一次）。合成数据已验算公式；**未在 GPU 上跑**（GPU 属主干）。
  运行：`PYTHONPATH=D:/junqi-dj/src;D:/junqi-dj/build`，`build/venv-rocm/Scripts/python.exe -X utf8 tests/p3b/adv_audit.py collect data/derived/hv16/dj-soup-cool.pt --envs 512`，再 `analyze build/advaudit/hv16.npz --json build/advaudit/report.json`。
- **M 零代码**：仿 `tools/s16c.py` cool2，`fresh.json` = `--warm-start HV16` + COMMON（其中 `--terminal-material 0.0`）+
  `--lr 1.25e-6 --lr-end 1e-7 --lr-decay-updates 40`；收割末 10 快照汤；筛选／确认沿用 s16d 的 eval 流程。
  归因需要同配方 terminal_material 1.0 的对照（cool2 已停，未完成）；晋升只看对 HV16。
- **E 几乎零代码** [核]：生产跑的是 CPU 裁判（检查点 `cuda_judge_library` 为空），CPU `collect` 已支持
  `--opponent <ckpt> --greedy-fraction 1.0` 和 `--opponent-pool`。G 说要先补 collect_gpu 的说法不适用。缺口：`make_policy(config.opponent, device=device)` 默认抽样，
  而冠军评测是贪心 → 加 `Config.opponent_greedy` 与命令行开关，传 `greedy=True`（约 10 行，`move_train.py` 1797 行附近）。
  注意：对手局只有学习方的行进入训练，每轮有效样本减半。
- **L 小改**：`assign_opponents`（398 行）现为池内均匀轮转 → 按在线胜率的 PFSP 权重 p∝(1−w)²（约 30 行）＋
  `greedy_fraction 0.5` 保留一半自对弈。G 提的"剥削者赢的局面作起点"在 CPU 采样器上不可用（`collect` 865 行：replay starts require the CUDA sampler）[核]，先不做。
- **雪球编排**（L 过门后）：`tools/league.py`：新冠军 → 剥削者 4 h → ≥0.55 入池 → 主线加固＋冷却＋汤 → 450 副 → 晋升 → 循环；每步写阶梯与面板，可断点恢复（同 djservice）。
- **B 零代码**：`junqi.belief_train`（`--warm-start-encoder`）＋ `search.py --belief`；`collect_four_dark` 是单进程 Python，吞吐先测。

## 5. 请主干裁定

1. 是否在下一段 GPU 空档跑 A（约 5 分钟）。2. A 过门后 M 与 E 的先后（我建议 M 先：零代码、直接检验根因；E 的 10 行补丁可与 M 并行写）。
3. 是否接受"专家知识不进奖励"作为今后候选的规则（写入 decisions.md）。

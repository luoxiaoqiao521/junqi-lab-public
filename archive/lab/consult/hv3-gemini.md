[cast] 已交给 antigravity（各出一份方案，只看不改，模型 它的默认，深度 high），进度日志：C:\Users\Admin\AppData\Local\Temp\cast-plan.znz7kb6i.log
[cast] antigravity 答完了，用了 4 分 42 秒
**结论：**
不建议立刻按 oracle 表直接重投入建大型联合神经网络（A），也不建议跳向无搜索端到端强化学习（D，算力差 3–4 个数量级）。**首选路线是“先过 60 分钟实证门禁，通过则主攻 A 的轻量落地版（根节点联合序列/交互信念模型 + 端到端库存一致投影与防误剪校准），随后叠加定向主动探子（B）与搜索不确定性修复”**。核心质疑在于：现有 oracle 表把**三件事混在了一起**——真实可推断的被动信息、开局本不存在于观察历史中的“先知红利”、以及确定性信念在 [selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h) 中压低战斗分支、放大 `width≈2` 回复命中率与搜索深度的机制红利。如果离线探针证明被动观测的师/军/司可推断上限已接近饱和，应立即改向“升级特征的轻量信念（E）+ 成本受控的顶三子信息探测（B）+ 搜索不确定性重构 / 浅层战略价值头”。

---

### 建议

1. **先跑 1 个 60 分钟双轨判别实验，拆清“oracle 混杂项”与“被动可观测上限”（决定是否真做 A）**
   - **做什么**：
     - **A 轨（约 25 分钟，现有 C++ 框架内做机制对照，回答 Q2）**：
       1. 导出已有 oracle 对比中 [do1::Choice](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L295-L298) 的 `depth / nodes / extensions / hits(laws) / ms`，核对 oracle 是否靠分支塌缩白嫖了更深层数；
       2. 补跑 4 个小对照（32 局开发集）：**(i) 等深度/等节点预算的敌方顶三子 oracle**（剥离深度红利）；**(ii) 仅对已移动 ≥2 次或已交战过的敌子注入顶三子真值**（剥离不可观测的开局先知）；**(iii) 拆解 `ReplyLaw`-only vs 战斗/评估-only 注入**（看增益主要来自 `width≈2` 选对敌方杀招还是来自吃子判断）；**(iv) 错标压力测试**（在 `alpha=0.5` 上把 15–20% 真顶三子与可疑子互换，检验搜索对“自信误判”的脆性），并排查 `enemy flag only` 跌到 42.2%/44.5% 的原因。
     - **B 轨（约 35 分钟，纯离线 Python，回答 Q1 能否立项 A）**：
       1. 用 HV2 Gen 1 已有的 1,000 局 HV1 自对弈成品局（按局 80/20 切分，严守无泄露）同时训练两个离线模型预测敌方 `{司, 军, 师, 非顶三}`：**基线 1** = 补齐跨子/轨迹汇总特征的 GBDT + 库存投影；**探针 2** = 轻量 Set-Attention/序列神经网络 + Sinkhorn/IPF 投影；
       2. 顺手用同一探针从敌方视角预测**己方**顶三子，免费拿到 HV1 自身泄露度（C）的首个量化基线。
     - **推翻/改向判据**：
       - **继续主攻 A**：仅已动子因果 oracle 仍 ≥65–70%、等预算下主力收益仍在、错标测试不崩盘，**且**神经联合探针把中期 `division+` 真实概率从 `0.40` 拉到 **≥0.50–0.55**（或早期从 `0.18` 到 **≥0.25+**）且显著优于特征增强 GBDT；
       - **改向 E（留在 C++ Forest）**：特征增强 GBDT 拿到神经探针 ≥85% 的离线收益，则先低成本升级现有 Forest，再直奔 B；
       - **改向 B + 搜索重构**：神经联合探针在敌方 `division+` 上提升 **< +0.03–0.05**（说明被动观测已近贝叶斯上限），或 15–20% 错标把胜率从 ~85% 打回 ≤55%（说明必须先修搜索对尖锐误判的脆弱性）。
   - **依据**：
     - **查过**：[selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L78-L84) 每次碰撞由 `do2::expand` 按结果数累加 `nodes`，[L106](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L106) 与 [L253](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L253) 按 `w<0.008` / `w<0.02` 截断，[L275-L291](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L275-L291) 迭代加深撞 `OutOfNodes` 才停；尖锐真值会把 3 路碰撞塌缩为 1 路，改变分支与层数。
     - **查过**：[selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L148-L154) 与 [L205-L213](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L205-L213) 用己方私有信念 `p` 驱动敌方 `ReplyLaw` 并只挑前 `opt.width`（~2）个回复深入，故敌方真值会同时大幅提升对手回复预测命中率。
     - **查过**：[BRIEF.md](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L33-L36) 的 dose-response 是全局一致向真值混合，零误判且含未动子信息；[L41-L44](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L41-L44) HV1 早期 `division+` 仅 `0.18`，中期 `0.40`。
     - **推测**：仅靠被动观察历史的贝叶斯最优后验，在开局前 20 步可能远低于 `0.5`，而 `flag-only` 倒退可能由小样本噪声或 [selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L194-L204) `specific=true` 禁用 `Forecast` 复用/旗压权重失衡叠加所致。
   - **代价**：约 60 分钟本地计算与少量诊断脚本（零线上 C++ 大改动、零云费用）。

2. **若过门禁，构建“根节点联合信念（A 具体方案）+ 二阶段定向探子与搜索护栏（B 轻量版）”（回答 Q1）**
   - **做什么**：
     - **一阶段（核心架构：根节点联合信念替代 [player.h](file:///D:/junqi-lab/build/consult/hv3/code/player.h#L7-L49) 的逐子 `refine`）**：
       1. **位置与延迟**：仅在 [Policy::choose](file:///D:/junqi-lab/build/consult/hv3/code/player.h#L83-L87) 根节点每步推理 **1 次**（约 1–3 ms），完全避开 HV2 Gen 1 叶子调用 65k 次导致 `1.55x` 耗时的陷阱；
       2. **结构**：以全盘存活/已阵亡棋子（≤100 token，单家 ≤25 子）及最近公共事件/走法序列为输入，用极轻量 2–4 层 Piece-Interaction Transformer（或跨子 Attention + 轨迹编码，~0.3–1M 参数），端到端输出每家 `子×军衔` 联合 logits；
       3. **库存一致与支持集保护**：先施加公共约束支持集掩码，再在训练与推理中统一做**支持集内有界 Sinkhorn / 对数域 IPF 投影**，按投影后分布计算损失（重点加权 `{司, 军, 师}` 与 `{炸, 雷}`）；同时修复 [player.h](file:///D:/junqi-lab/build/consult/hv3/code/player.h#L27) 直接跳过 `base[Flag]>0`（大本营非旗子无法被行为模型细化）和 [player.h](file:///D:/junqi-lab/build/consult/hv3/code/player.h#L40) `project_intervals` 不收敛就整家静默丢弃的问题；
       4. **防误剪校准**：对可行支持内的顶三子施加温度校准与概率地板，避免真实师/军/司被过早压到 `0.008`/`0.02` 以下触发 [selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L106) 截断。
     - **二阶段（突破被动上限：定向 B + 搜索护栏）**：
       1. 在搜索中对**高威胁/前线未明敌子**的 `P(top3)` 不确定性降低赋予**有上限、阶段衰减的探子奖励**（绝不用全局熵奖励，防止无意义送子）；
       2. 在 [selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L205-L213) 选 `leaders` 时，当威胁子 `P(top3)` 仍高但均摊权重分散时，为“假设该子为顶三子”的高危反击保留风险回复槽，并对含高 `P(top3)` 的碰撞放宽 `w<0.02` 截断。
     - **为什么不直接选其他单一选项**：
       - **单选 B**：没有可靠信念识别“哪些子值得探”及探后准确连锁更新，容易重演 HV2 Gen 1 调权重越调越差；
       - **单选 C**：对阵当前自身信念仅 `0.18/0.40` 的 HV1 收益远小于提升己方识别力，且主动伪装会牺牲战术效率；应先做监控指标，待对手变强再入策略；
       - **单选 D（无搜索 DeepNash）**：0.6 局/秒本地算力与 <60 分钟单轮约束下，纯无搜索 RL 追平 8 层 C++ 战术搜索（+350 Elo）不现实；
       - **单选 E**：受限于 [player.h](file:///D:/junqi-lab/build/consult/hv3/code/player.h#L28-L29) 逐子独立打分与跳过 HQ/静默回退的结构瓶颈，单靠堆数据天花板低。
   - **依据**：
     - **查过**：[BRIEF.md](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L22-L31) 敌方顶三子单拎出即占双明 85.2%（全真 96.1%）、四暗 83.6%（敌全真 95.3%）；[BRIEF.md](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L14-L17) HV2 Gen 1 改叶子评估带来 1.55x 耗时且 +16/+17 Elo；[player.h](file:///D:/junqi-lab/build/consult/hv3/code/player.h#L27-L46) 现有 `refine` 已做逐家 `project_intervals` 但打分逐子独立、跳过 `base[Flag]>0`、投影失败直接 `continue`；[selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L89-L92) `eval` 无任何信息价值项。
     - **推测**：每个成品局含数百个“局面×棋子”监督标签，监督训练联合信念比 RL 样本效率高 2–3 个数量级；且根节点每步单次小网络前向可将额外耗时控制在 <5%。
   - **代价**：需要在单 C++ 核心集成轻量前向推理（手写极简 C++ 矩阵算子或引入轻量推理库）、构造自对弈数据集（建议 5k–20k 局，本地数小时或云端几十分钟）并补充严格隔离与序列化回归测试。

3. **建立“1–5 分钟双层离线门禁”，替代 15–25 分钟对弈作为内循环筛子（回答 Q3）**
   - **做什么**：
     - **第一层（<60 秒，分布与风控门槛）**：在固定 300–500 局留出成品局上（按开/中/残局分层），计算：
       1. **战术加权 Top-3 NLL & Brier Score**（4 分类 `{司, 军, 师, 非顶三}`，按“敌方存活、可动、临近铁路/接触线”加权，不让已近饱和的军旗和边缘工兵/排长稀释指标）；
       2. **三条防崩盘红线**：真顶三子被判 `<0.02`（对应 [selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L253) 截断线）的漏判率不得上升；高置信预测（`P(top3)>0.5`）的校准误差 ECE 受控；库存投影失败率 = 0%。
     - **第二层（2–5 分钟，决策级代理指标 `ΔV_oracle`）**：
       1. 一次性离线筛选 400 个高价值分歧局面（即普通 HV1 与敌方顶三子 oracle 选招差异大的局面），预存每个合法根走法的 `Q_oracle(s, a)`；
       2. 每次迭代让候选信念驱动 HV1 实际跑一次搜索选招 `a_cand`（6 核下 `400 × 0.12s / 6 ≈ 8 秒`），计算**相对 HV1 的期望 oracle 收益 `E[Q_oracle(s, a_cand) - Q_oracle(s, a_HV1)]`**、**大漏招率（显著劣于 HV1 的比例）**、以及平均 `depth / nodes / ms`；
       3. 先用现有 `alpha=0 / 0.25 / 0.5 / 1.0`、`flag-only`、HV2 Gen 1 校准该代理指标与真实 Elo 的单调相关性；通过双层门禁后才进 15–25 分钟 held-out 对弈。
   - **依据**：
     - **查过**：[BRIEF.md](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L14-L17) HV2 Gen 1 离线预测败旗很准但实战无效，证明纯监督指标（AUC/全局 NLL）无法反映“信号是否能改变搜索选招且不拖慢节点速度”；[BRIEF.md](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L8-L9) HV1 每步 100–125 ms，[L49](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L49) 6 核机器。
     - **推测**：固定局面的 `ΔV_oracle` 能捕捉“信念 → ReplyLaw → Search → 选招”的完整耦合（包括自信误判导致的错招），但无法捕捉多回合主动探子收益，因此仅用于内循环快筛（尤其是 A/E 迭代），B 类改动仍须短局对弈终验。
   - **代价**：一次性搭建约需半天（抽样 400 局面 + 预计算 `Q_oracle` 约数分钟），后续每轮评测 <5 分钟。

4. **修复雷/炸弹部分揭露注入并补齐 4 暗友方诊断**
   - **做什么**：在诊断工具中改用“基于合法库存支撑集的投影/重采样揭露”替代单子置零，补测“仅敌方雷+炸弹”和“敌方顶三子+炸弹”的得分；同时核查四暗下“仅友方真值 = 56.3%”时，[selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L156-L170) 是否因友方回复权重锁死在公共信念 `p.shared` 而压低了友方信息价值。
   - **依据**：
     - **查过**：[BRIEF.md](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L24-L31) 敌方顶三子（85.2%/83.6%）与敌方全部真值（96.1%/95.3%）之间仍有约 11 个百分点（约 +250 Elo）缺口，而 [L38-L39](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L38-L39) 雷/炸弹注入因破坏库存一致而崩溃未测。
     - **查过**：[selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L156-L170) 明确写着四暗友方策略权重只用公共输入（`p.shared(n)`），仅结局期望按私有支持修正。
     - **推测**：四国军棋里敌方炸弹直接决定己方司/军/师敢不敢压上，雷决定夺旗路线，那 ~+250 Elo 中相当大一块可能来自雷/炸弹；若四暗友方真值也仅能通过 `p.p` 影响结局、不改变友方行动预测，则 56.3% 低估了友方协同的真实价值。
   - **代价**：极低（1–2 小时诊断改动，不触碰正式对局规则）。

---

### 风险

1. **对主推荐（A 路线）的最强反驳与最佳替代方案**
   - **最强反驳**：
     1. **被动可观测天花板**：oracle 给的是“上帝真值”，但棋子未充分交手前观察历史本身信息不足；如果 HV1 现有 `prior + 约束传播 + LightGBM + project_intervals` 已经榨出了大部分可推断信息，重做神经联合信念可能只换来几十 Elo 甚至重演 HV2 Gen 1。
     2. **尖锐误判的非对称雪崩**：[selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L106) / [L253](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L253) 的概率剪枝与 `width≈2` 极度怕“把真司令判成 1%”，现实模型不像 `alpha` 均匀混合那样零误判。
     3. **自对弈回声室（过拟合 HV1 习性）**：只在 HV1 自对弈上学出的联合序列信念，可能记住了 HV1 特有的出子套路，打 HV1 分数虚高，换对手（或自己更新版本后）立刻失效。
     4. **8–16 ply 战略视野缺口**：[BRIEF.md](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md#L46-L47) 显示 91–93% 的败旗在**提前 2–4 个己方回合（四人局 = 8–16 ply）**已注定，超出 [selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L32) `depth<=8` 视野，单纯换好信念并不能直接修补中盘战略与 2v2 协同。
   - **最佳替代方案**（当 60 分钟门禁证伪 A 的空间，或作下一代演进）：
     - **“轻量信念升级（E + 跨子特征/修投影）+ 定向主动探子（B）+ 根/浅层学习型战略价值与回复先验（搜索结合的轻量 ReBeL/AlphaZero 混合）”**：放弃纯无搜索 DeepNash（D），保留 HV1 的 C++ 战术搜索与无策略融合约束，但在**根节点/浅层（≤2 ply，避免 65k 叶子耗时）**引入从自对弈结局训练的**信念态战略价值头 + 改进 `ReplyLaw` 策略先验**，专门解决 8–16 ply 的中盘布局、夺旗攻防与主动探子定价。

2. **现有测量未覆盖的盲区（回答 Q4）**
   - **32 局样本统计误差未报**：32 局（即便双边配对 64 盘）的标准误仍约 ±6–9 个百分点；`flag-only` 42.2%/44.5% 与 `partner-only` 56.3% 究竟是噪声还是机制回归（如 `specific=true` 破缓存、旗压过拟合），目前无置信区间与耗时/深度日志可判。
   - **搜索树内非碰撞走法不更新信念**：[selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h#L78-L79) 将 `m.conditional` 只传给 `do1::contacts`，而传给 `do2::expand` 的是未条件化的原 `p`，导致树内 8 ply 推演无法从敌方“凶猛前冲/回避”等行为动态更新后续层信念。
   - **投影失败率与 HQ 跳过的影响未测**：[player.h](file:///D:/junqi-lab/build/consult/hv3/code/player.h#L27) 跳过 `base[Flag]>0` 且 [L40](file:///D:/junqi-lab/build/consult/hv3/code/player.h#L40) `project_intervals` 失败即整家放弃细化，实际对局中触发频率未知。
   - **雷/炸弹价值盲区**：占顶三子与全真之间 ~11% 胜率差的关键部分因崩溃未测。
   - **己方信息泄露（C）与对手多样性盲区**：从未测过 HV1 自己有多容易被看穿，也未测跨对手/跨布阵池泛化，且缺乏“等墙钟时间 vs 等节点数”的对比。
   - **2v2 友方信号传递与协同盲区**：四暗下友方 `division+` 仅 `0.14/0.21`，且搜索不建模友方私有信息驱动的配合，双明与四暗在协同架构上可能需要不同侧重。

---

### 要用户拍板的

1. **是否把“60 分钟双轨判别实验”设为立项硬门禁？**
   - **可选做法**：(a) 先跑 60 分钟机制对照 + 离线可观测上限探针，按结果在 A / E / B+搜索重构间拍板；(b) 跳过离线探针，直接开干 A（联合神经信念）或 B（信息搜索）。
   - **推荐**：**(a)**。1 小时就能避免几周投入撞上被动观测天花板或重演 HV2 的低回报。

2. **若门禁确认神经联合模型明显强于 GBDT，C++ 侧推理与算力路径怎么定？**
   - **可选做法**：(a) 在单 C++ 核心内写极简零依赖前向算子（适合 <1M 参数的小 Transformer/MLP，几百行 C++，易保持确定性与 <3 ms 延迟），必要时批小额云 GPU 做离线数据生成与训练；(b) 引入 ONNX Runtime / LibTorch 依赖；(c) 坚决不引入神经网络，只做 GBDT 特征升级 + B/搜索改造。
   - **推荐**：**(a)**（先纯本地用现有 1,000 局跑完 60 分钟探针，确认显著收益后再向用户报云训练预算）。

3. **信念模型是否要设立“非 HV1 跨对手验证池”防自对弈过拟合？**
   - **可选做法**：(a) 本轮只用 HV1 自对弈数据与 HV1 held-out 验收；(b) 训练与离线门禁混入历史旧冠军/不同温度配置或扰动策略的成品局，强制跨策略泛化。
   - **推荐**：**(b)**，代价很低（复用历史版本自对弈局），能直接挡住“只背会 HV1 习性”的虚假收益。

---

### 没查到的

（本轮仅读取了项目目录 `D:\junqi-lab\build\consult\hv3` 内的 [BRIEF.md](file:///D:/junqi-lab/build/consult/hv3/BRIEF.md)、[player.h](file:///D:/junqi-lab/build/consult/hv3/code/player.h)、[selective.h](file:///D:/junqi-lab/build/consult/hv3/code/selective.h)，未读取外层仓库代码及同目录其他输出文件）

- `forest.h`、`choice_features.h`、`Activity` 的具体特征集（不知道现有 LightGBM 已经用了哪些历史轨迹/跨子特征），以及 `seat_posterior_detail::project_intervals` 的具体算法与实战不收敛率；
- `do1::evaluate`、`do1::contacts`、`do2::expand`、`ReplyLaw` 的具体实现与耗时占比；
- `tests/hv1/profiles.json` 中 `depth / roots / width / cap / temp / discount / blend / conditional / reduce / finish / calibrated_plies` 的实际配置值；
- 诊断实验里“向根信念注入真值”的具体代码（特别是四暗注入友方真值时是否同步改了 `p.shared`，以及雷/炸弹注入触发的具体崩溃断言）；
- 32 局开发集是否为双边配对（32 盘还是 64 盘）、置信区间、开局布阵池多样性，以及表中各 oracle 行对应的实际平均搜索深度、节点数与每步耗时。

[接下来] 它的依据逐条回代码核实；跟你自己那份对照，合成一份给用户，两份不一样的地方写明各自的理由。向用户汇报时，说清哪些出自 Gemini、哪些你核实过。
[会话 ID：antigravity:c18ada0c-bfd5-43f1-b899-26184d8a5d43]
[cast] 追问或复核请用 --resume antigravity:c18ada0c-bfd5-43f1-b899-26184d8a5d43（无需再加 --to）

# P0b DeepJunqi 外部标尺（主干 junqi-lab-40，2026-12-19）

结论 完成第 1 协议（库发牌）：HV11 对 DeepJunqi 发布行棋网络 gen18118（贪心、无搜索）得分 0.020 ± 0.009（175 局计分：2 胜 3 和 170 负；25 局因 D08 退场口径分歧剔除）。即使剔除局全部判 HV11 胜，得分也只有 0.14，远低于 PLAN_1219 的 0.35 分流线 → 按方案应转 P3B（学得策略＋信念＋采样世界搜索）；转向须用户审阅。
原因 两个裁判逐手一致（合法着集、碰撞结果、亮旗、轮次、结局），映射经边集同构核实，故差距不是桥接错误。对局平均 131 手即分胜负（我方自对弈约 180 手），DeepJunqi 每手约 25–80 ms（4 线程 CPU）、HV11 约 120–190 ms。DeepJunqi 在约 100 万局 PPO 联赛中训练的端到端策略，明显强于我方"选择性搜索＋手设子力表＋学得修正"路线。
做了什么 arena 新阶段 serve（tests/p0b/serve.h，我方裁判＋HV11 行服务）；tests/p0b/bridge.py（锁步与对局驱动）；tests/p0b/launch.py（WMI 脱离会话启动）；DeepJunqi 源码与权重隔离于 build/quarantine/deepjunqi，独立环境 build/venv-dj；DIFFS D08。
门槛 ①映射：我方道路／铁路边经公式映射后与 DeepJunqi 完全一致（铁路 92、全部 288）：通过。②锁步 0 差异：未通过——随机走子 200 局 64 局在退场口径分歧（D08），其余各项逐手一致；按"分歧局剔除"处理。③隔离：HV11 只读自身 View（serve 与 yard 同一路径）：通过（沿用 EXT1a 48/48）。④对局：100 副×双方换边：完成。
产物 build/p0b/match_lib.jsonl（每局一行，聚合用）、build/p0b/lockstep200.log、matchA.log、matchB.log；exe build/fw1/p0b1.exe sha256 bb2d913d…523ec9。
未确认 只测了 DeepJunqi 纯策略（未测其采样世界搜索，应更强）；只测库发牌（人类阵型留出集与各自选布未测）；DeepJunqi 训练用"无跳过"规则，QQ 实际口径 pending。
关键数 牌号 split 1 60000–60099（200 局）；权重 policy sha256 e784bda5…612b7f、belief 5ddba211…aadb81（CC BY-NC-SA，仅本地标尺）；HV11 平均 166 ms/手、DJ 81 ms/手（与 28 线程产数同时运行）。
待决问题 是否按 PLAN_1219 转 P3B（须用户审阅；方案拟由 Gemini 商议后提交）。
复盘 疏漏：此前 89 布局与家族内对比使我方从未发现与外部强策略的差距（根因 4 古德哈特的实证）。不足：锁步门预设"0 差异"过严，退场口径差异应预先列入 DIFFS。改进：外部标尺常设，每次晋升报 DJ 分数。

## P3B-0A 外部阶梯（2026-12-19 夜）

HV11 对 DeepJunqi 内置启发式（库发牌 split 1，50 副×换边，build/p0b/match_heur.jsonl）：对 strong 0.739±0.044（90 局计分，10 局 D08 分歧剔除，平均 161 手）；对 railguard 1.000（100/100，平均 93 手）。阶梯：railguard ＜ strong ＜ HV11 ≪ DJ gen18118（0.020）。按 PLAN_P3B 规则（HV11 对 strong ≥0.70）→ P3B-0C 冷启动可用 HV11 对局（lc1 夜间产数）作模仿语料，优于 strong。

## v3 规则复测（2026-12-19 04:17Z）

规则 v3（＝DeepJunqi four-dark-v1）下 HV11 对 DJ gen18118 50 副（split 1 60300–60349）：100 局全部计分、0 裁判差异，HV11 得分 0.030（v2 剔除口径为 0.020）→ 结论不变，锁步门在强对局上通过。

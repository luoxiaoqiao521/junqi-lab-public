# JQPV0001 原生首代与表达缺陷

第 770–771 轮接通常规模开局的单席策略执行、同根自然结果对照、梯度更新、保存、重载及关教师完整局。使用既有不亮旗规则，父代从固定初始化生成，对家固定旗路，敌席为旗路或原生碰撞评估。首代使用独立生成阵。v4 真阵版本本批未达磨刀石晋级线，暂未将其用作教师或正式对手。权重未晋级。整库日志为 CHECK PASS（159.97 秒）。中台收口因计划末阶段没有研究裁决行标记为 blocked，专项裁决为 inconclusive。保留两份原始回执，以新的只读核验确认，不重跑首代。

| 证据 | 实测 |
| --- | --- |
| 同根两手，各自自然续算 | 48 对，无截断，1 对自然队分不同 |
| 参数及重载 | 1 条探索标签、2 次梯度更新。父子权重不同，子代重载逐值一致 |
| 完整评估 | 12 对，全部实际换着。11 对队分同，1 对负转和，均值 +4.17 点 |
| 执行时间 | 专项约 6 秒，峰值内存未测 |

训练验证的是工程链路。单个裁判暗盘给出的反事实按探索性标签留存，不能兼任四暗真值。自然结果增量只有一对负转和，远不能确认稳定收益。用同样对手重复出和局会增加手数，却几乎不增加可学的方向。需要扩大相容暗盘、固定陌生搭档和规则分层，再验证是否值得训练。

## 可证的模型局限

1. 同一盘面和可见历史，静步分别设为零和上限前一手，`JQPV0001` 生成逐值相同的输入和分布。裁判在同一合法静步后分别继续与自然和棋。只靠增量训练无法消除同输入冲突。先给时钟可追溯的编码版本，独立验收旧权重及新特征消费。
2. 策略头每手打分是共享上下文与十维动作向量的点积。20、24 两源各可选 21、23 两落点，且四着对本例合法，排长和司令仍被迫对两个落点作同序排序。动作交互升级应另开票，通过同局面反序偏好再比较棋力。
3. 同观察可能对应不同后续，原生裁判上的单真实暗盘分差只描述该盘和冻结应手。模型若把此标签泛化为确定建议，会在未知布局下作高置信错误。先做根局面相容反例与固定三席续局，再估训练密度。

军棋布局先验研究提供了从布局槽位统计、再用局中证据更新的可借鉴做法。按本地验证区别边际预测与团队分数。[四暗棋子推断](https://research.ibm.com/publications/analyze-and-guess-type-of-piece-in-the-computer-game-intelligent-system)

Expert Iteration 将规划改善与网络泛化分开。论文主实验是 Hex。迁移到四暗时，规划还需遵循每席观察与同信息决策，并用独立搭档验证。Other-Play 的 Hanabi 结果提示需要陌生搭档对照，军棋只有硬规则和信息都保持的对称变换可直接复用。[Expert Iteration](https://proceedings.neurips.cc/paper/2017/hash/d8e1344e27a5b08cdfd5d027d9b8d6de-Abstract.html) · [Other-Play](https://proceedings.mlr.press/v119/hu20a.html)

[阶段回执](../../build/serial/verify-first-native-public-policy-generation-692d56b93b21d3aa997c/0.json) · [整库回执](../../build/serial/verify-first-native-public-policy-generation-692d56b93b21d3aa997c/1.json) · [父子与逐局证据](../../build/public-policy-generation/verify-first-native-public-policy-generation-692d56b93b21d3aa997c/evidence.json)

## 第 772–773 轮静步修正

第 772 轮核对首代两个权重指纹、原专项和整库日志，确认目前研究结论未定，未重启旧合同。第 773 轮新增 `JQPV0002` 模型编码。仅当值席的新输入使用一个原来固定为零的当值通道记录静步计数，保留合法列表和模型宽度，按文件版本和规则哈希重载。旧编码默认可读，跨编码输入拒绝。

同盘面不同时钟的合成例和 128 手严格复盘均匹配实际计数，整库检查 161.76 秒通过。测试权重专门验证输入消费，未用新编码训练或评定棋力。动作头结构待独立处理。峰值内存未测，未删除产品模块。 [回执归档核对](../../build/serial/distinguish-public-quiet-with-versioned-policy-input-8a760e2c6751b0a6a1bb/0.json) · [整库与复盘验收](../../build/serial/distinguish-public-quiet-with-versioned-policy-input-8a760e2c6751b0a6a1bb/1.json)

# 同一残局首步对照

基线 `b94ce69976f66e548c407ed4f77f5e52e9f7461c`。从 16 个预定混合策略种子 67000–67015 生成临时棋谱。逐手核验后取原局走静步即可触发规则判和的最后一个决策点。每个点比较原静步与按合法动作顺序选出的最多四种交战候选。该选择有成本上限，结论不覆盖其它动作与较早残局。

每个决策有原隐藏布局及两个合法换子变体。变体从合法初始布局提出，必须重放整个前缀且逐步保持本席视图、碰撞结果、淘汰、亮旗及计数一致。固定某个首步跨所有世界比较。续局后四席分别用全随机或全启发式两个配置，每格八个成对种子，随机流按席固定。这里是敏感性样本，没有估计真实暗子后验概率。对应各格的未知赛果界来自截断，其含义不是置信区间。

16 个静步分支在所有检验格均立即得 0.5。29 个交战候选中，1 个所有测试格均高于 0.5，11 个所有格的经验上界不高于 0.5，17 个对布局、应手或小样本敏感。候选未进入训练，也未自动更换棋手。

唯一全格胜出的线索为种子 67010，第 700 手后北席：走 111→106 立即和，走 59→58 的 3×2×8 次模拟均赢。北席当时看到目标占位但军衔未知。两个交换变体未穷尽目标可能身份与棋手应手。须追加针对目标身份的相容布局和对手反例，才能决定作为一般教材还是特定场景。原始棋谱可按种子重建，不必保存含全明布局的额外文件。

## 查找到的成熟方法及迁移代价

- **工业离散事件仿真。** Law 的教材及 Glasserman、Yao 的原论文讲如何让选项共享随机输入，再测配对差。这里复用裁判前缀和按席随机流，成本低。动作分叉会改变后续随机事件，不能假定配对必然降低方差。[Simulation Modeling and Analysis](https://www.mheducation.com/highered/product/Simulation-Modeling-and-Analysis-Law.html) · [共同随机数原论文](https://business.columbia.edu/sites/default/files-efs/pubfiles/4261/glasserman_yao_guidelines.pdf)
- **扑克与暗信息搜索。** OpenSpiel 的教学和重采样接口提供了从相同信息状态抽取假设世界的先例。ISMCTS 原论文解释逐世界选最优会产生策略融合。项目先用合法回放筛兼容世界，成本可控。完整信念、对手建模和搜索的迁移成本较高，扑克 CFR 的求解设定也不能直接套给四席团队。[OpenSpiel 教程](https://colab.research.google.com/github/google-deepmind/open_spiel/blob/master/open_spiel/colabs/OpenSpielTutorial.ipynb) · [信息集重采样](https://openspiel.readthedocs.io/en/stable/api_reference/state_resample_from_infostate.html) · [ISMCTS 原论文](https://eprints.whiterose.ac.uk/id/eprint/75048/1/CowlingPowleyWhitehouse2012.pdf)
- **强化学习的规则时限。** Sutton、Barto 的教材可用来审核状态编码与回报。Pardo 等区分规则时限和实验截断。只有按规则可知或可由可见历史重建的判和压力才可能加入策略。线性 softmax 给每个动作加相同的计数项会抵消，因此后续应验证计数与静步或碰撞的交互。[强化学习教材](https://mitpress.ublish.com/book/reinforcement-learning-an-introduction-2) · [Time Limits in RL](https://proceedings.mlr.press/v80/pardo18a)
- **仿真软件测试。** NIST 的变形测试先固定应保持的不变量，再改会改变结果的条件。改变相容暗子时，前缀视图与候选应保持一致。换动作时，分支可改变赛果。适合用小夹具守住信息隔离，不需要新框架。[NIST 仿真验证论文](https://www.nist.gov/publications/metamorphic-testing-continuum-verification-and-validation-simulation-models)

## 缺陷审核顺序

1. 已修复缺少同前缀对照的诊断缺口，保和以裁判实际判决验证。
2. 已修复配对函数只比较首手座位的缺口。新增完整布局、被替换席与首手身份匹配以及重复、不完整区组拒绝。旧 L2C 归档重算结果一致，本轮拒绝错位、少席和重复块输入。
3. 判和压力当前只进入本次研究诊断。基础软件仍缺少从可见历史构造该特征及证明排序变化的对照，下一票验证同盘面不同合法历史，复核规则可见性后再决定接入。先检查 67010 存在的易错底牌。
4. 六维权重续训入口、通用实验与任务身份耦合、评测与提交的职责分离需另票核验。已拒绝的六维候选无须先续训。回放解释版本与验证耦合在策略评分发生兼容变更前单独处理。

复现：`python tools/diagnose_draw_branches.py --out docs/REPORTS/draw-branch-repro.json`。完整 check 退出 0，48.035 秒，黄金日志不变。首次检查的自包含头文件失败已修复，原输出另存 build/draw-branch-first-check.txt。诊断 14.516 秒，峰值内存未测。JSON SHA256 `9aea6f3abc9527b772558173ad23ea06b63e15c0ae3d9adc1de9f6738715bbc3`。无 QQ 兼容或棋力晋级结论。

# 项目接手文档整理

代码核查基线 `49ad0ca98f5abf24f94dd50eb3c2b8511854c94d`，文档票 `document-project-handoff`。本轮仅文档与状态说明，不启动训练或派发实验。

## 交付

- 新增 [PROJECT_GUIDE.md](../PROJECT_GUIDE.md)：产品与研究边界、代码入口、数据流、学习器、真人资料、证据范围、待审缺陷、续跑及新窗口提示词。
- 根 README 区分现有学习能力和发布默认，修正“学习仍是未来能力”的过期说明。
- ops/README 改为实际 Windows 串行机制，明确票内自动接续和跨票主控决策的区别。
- 旧 HANDOFF_AUDIT 保留历史内容，标明日期与当前索引。
- progress 的过期 current 字段与最近已完成实验 task 对齐；唯一 next、实验 baseline、历史回执和 serial 均保留。

## 核查与边界

已查看核心类型、规则/轮转、观察、策略与学习路径、模型制品校验、原谱审计及近期产物、工程和中台合同。核查期间 Windows junqi-serial 在线，running/queued/retrying/unknown 均为 0。没有打开 QQ、执行旧软件、修改数据/第三方目录、认证或网络。

已知身份的启发式数字比较、策略表示别名、续走者能力不足、严格前缀缺口和跨票自主研究未实现等问题已集中列为审查项；本票不改代码，也不把检查器通过写成棋力改善。

验证：62 个本地文档链接存在，Markdown 代码围栏成对，文档均在 500 行预算内；task/progress/serial JSON 可解析，current 与最近实验 task 一致，唯一 next 保留。`tools/check_scope.py` 通过（7 个路径），`git diff --check` 通过，主控复核差异。代码未变，不重复全量产品 check 或训练。上次代码票的 check 日志为 `build/serial/compare-archive-cycle-exit-values-039822fdf0c619af87d3/2.log`，101.36 秒通过；它不是本轮重新运行结果。实际浏览器、QQ 兼容与独立外审仍未验。

耗时与峰值内存：本票未专门测量。删除内容：只替换已过期的现役说明，没有删除历史报告、用户数据或三个原有未跟踪文件。未写入个人/全局 agent 记忆。

下一实验仍为 `qualify-public-cycle-exit-condition`，尚无执行脚本。接手者先核实状态、确定公开条件和反例，再按真实 HEAD 开新票；不得触发本票保留的旧 serial。

# D2 文字盘点

| 盘点口径 | 结果 |
| --- | --- |
| 文件 | 88，573,860 B；仓库文件取开票 Git blob 字节，全局技能按本机文件计量 |
| 范围 | 根 AGENTS、docs 与 ops 顶层 Markdown、研究计划、两个全局技能；本工作树无 .coreflow，历史回执由索引查阅 |
| 近 30 天证据 | Muyu 项目工人派发 31 个，读到近期完整工具记录 30 个、部分 1 个；[本机计数](../../build/d2-agent-text-audit/open-counts.json) |
| 计数 | 28 个文件有可确认的显式读取，60 个未观测。每派发每文件计一次。只计能识别路径的直接读文件调用；缺记录及间接读取未判定 |
| 引用列 | 开票 → 本轮；A = AGENTS，N = CONTINUE，P = 派票模板，K = check，— = 无直接静态引用 |
| 分类列 | A 复述、B 可执行、C 判断、D 归档、E 过时；同文按主张拆分 |

| 文件 | 开票字节 | 引用 | 工人可见读取数 | 主张分类与处置 |
| --- | ---: | --- | ---: | --- |
| `AGENTS.md` | 8,851 | — | 9 | A 日志与门禁复述；B 回执字段；C 八红线、隔离、停票、研究约束；D 历史授权；E 默认通读历史 |
| `~/.claude/skills/agent-autoloop/SKILL.md` | 22,184 | — | 1 | C 工具路由与审批；D 现役项目派票已迁移，技能只读 |
| `~/.claude/skills/workflow/SKILL.md` | 7,776 | — | 1 | C 研究、执行、评审工作流；项目冲突由项目规则裁定，技能只读 |
| `docs/AGENT_ROLES.md` | 1,118 | — | 0 | D 早期分工、认证和只读审查证据；E 固定代理分工已被现役派票取代 |
| `docs/ARENA_RESEARCH_CONTRACT.md` | 7,656 | — | 0 | C 评测与反馈独立；D 人工调试案例 |
| `docs/BACKLOG.md` | 16,249 | N | 1 | C 决策队列；D 延后及已否证路径；主控保护 |
| `docs/COMBAT_PRECEDENCE.md` | 2,280 | A | 10 | A 规则参数与顺序可查实现；C 实验口径；D P0-02 裁定保留 |
| `docs/COMPLEXITY_RULES.md` | 3,775 | A, N | 7 | A 棘轮数值由脚本给出；C 最小改动、冻结物和信息边界 |
| `docs/decisions.md` | 41,171 | A → — | 26 | D 用户裁定、订正与历史授权；按票查阅 |
| `docs/DIFFS.md` | 1,028 | A | 0 | D 规则差异和证据出处 |
| `docs/DISPATCH_TEMPLATE.md` | 1,976 | — → A | 6 | A 票号身份与门禁；B 派单、格式 R、引用锚点；C 段间证据和停止 |
| `docs/ENGINEERING_RULES.md` | 7,951 | A | 28 | A 文件及产品预算；B 函数长度与回执；C 合并、复现、发布和研究门禁；D 旧队列 |
| `docs/EVAL_PLAN.md` | 8,524 | A → — | 0 | C 冻结对照、配对分母、块不确定性、晋升与资源口径 |
| `docs/HANDOFF_COORDINATOR.md` | 9,140 | — | 4 | D 早期协调回执；E 固定单工、旧范围路径；A/B 重复的预算与回执字段 |
| `docs/LOG_FORMAT.md` | 1,210 | — | 0 | A JSONL 的字段与版本可查生产入口；C 对齐及可复现契约 |
| `docs/MVP_TASKS.md` | 3,629 | — | 0 | D 早期本地回放任务和验收 |
| `docs/OPEN_QUESTIONS.md` | 1,474 | — | 0 | C 规则未知项、证据等级；D 待决来源记录 |
| `docs/PIECE_ECONOMY_BACKLOG.md` | 6,342 | — | 0 | C 战术假设与可检证据；D 既有比较 |
| `docs/PLAN_EXPERT_FIRST.md` | 3,833 | — | 0 | C 人类教师、方法与方向取舍；D 已测路线 |
| `docs/PLAN_LEARNING_LOOP.md` | 6,706 | — | 0 | C 隔离与学习链要求；D 早期取舍；E 先蒸馏 v3 已被覆盖 |
| `docs/PREFLIGHT.md` | 6,222 | P | 6 | C 可证伪检查及停点；D 已发生事故与引用依据 |
| `docs/PROJECT_GUIDE.md` | 26,724 | — | 1 | A 工程脚本复述；C 入口及证据边界；D 历史快照；E 旧任务指针、范围路径和默认读历史 |
| `docs/PUBLIC_SOURCE_SECURITY.md` | 1,156 | — | 0 | C 发布与本机数据边界；D 旧研究输入合同 |
| `docs/REPORT_INDEX.md` | 93,011 | — → A | 1 | D 回执索引和订正；E 旧现役派票指针 |
| `docs/RULE_REGRESSION_COVERAGE.md` | 3,194 | — | 0 | A 已测用例入口可定位；C 证据缺口；D 逐次复验证据 |
| `docs/RULE_TESTS.md` | 3,142 | A → — | 0 | A 自动测试清单；C 外部兼容性验收边界 |
| `docs/RULESET_DRAFT.md` | 1,713 | A → — | 0 | A 可运行参数在配置；C 未确认语义；D 来源与实验取值理由 |
| `docs/STRATEGY_HYPOTHESES.md` | 783 | — | 0 | C 对局可证伪解释；D 已观察结果 |
| `docs/TASK_AMENDMENTS.md` | 4,116 | A | 10 | C 信息用途、回放分级和验收；D 顺序、待决及授权记录 |
| `docs/TASKS.md` | 6,320 | A → — | 9 | D 开工历史与早期授权；E 当前唯一指针已移至 CONTINUE |
| `docs/TICKET_B1.md` | 2,223 | — | 1 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_BB.md` | 2,416 | — | 2 | C 活动票的样本、隔离、停止和验收口径 |
| `docs/TICKET_C1.md` | 14,170 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_C2.md` | 10,033 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_C3.md` | 11,399 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_C4A.md` | 8,473 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_C5.md` | 9,565 | — | 1 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_C5B.md` | 11,506 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_CHAIN_H.md` | 5,096 | — | 2 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_D2.md` | 4,308 | — | 1 | B 七项机械检查；C 不可删项及消融分期 |
| `docs/TICKET_K1.md` | 3,573 | — | 2 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_OPS1.md` | 2,798 | — | 1 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_P0_00.md` | 1,810 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_P0_01.md` | 1,767 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_P0_3.md` | 16,818 | — | 1 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_P0_3B.md` | 9,676 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_P0_3C.md` | 6,274 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_R1.md` | 4,388 | — | 2 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_S0.md` | 2,400 | — | 1 | C 活动票的战术样本、预算、停止与验收 |
| `docs/TICKET_T0.md` | 3,776 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_T1.md` | 4,211 | — | 0 | D 历史票的假设、样本、停点与验收，按票检索 |
| `docs/TICKET_T2A.md` | 5,147 | — | 16 | D 历史票的假设、样本、停点与验收，按票检索 |
| `ops/BOOK_TACTICS_QUEUE.md` | 13,288 | — | 0 | C 战术证明和复现门槛；D 旧队列 |
| `ops/CONTINUE.md` | 3,826 | A | 28 | C 唯一下一票、隔离和停点；D 已否证配置与冻结证据；主控保护 |
| `ops/CYCLE_REVIEW.md` | 10,371 | — | 0 | C 有界研究与审核；D 旧阶段调度 |
| `ops/HANDOFF.md` | 944 | — → A | 1 | C 接手、授权与范围；E 旧调度状态命令 |
| `ops/junqi-midgame-takeover-task.md` | 824 | — | 0 | D 接管票合同与证据入口 |
| `ops/MVP_SKILL.md` | 868 | — | 0 | A 启动脚本入口；C 本地复盘边界；D MVP 说明 |
| `ops/PROMOTION_PANEL.md` | 1,414 | — | 0 | C 晋升比较、冻结和互换隔离；D 已用面板 |
| `ops/README.md` | 5,663 | — | 0 | A 机器合同已由脚本表达；D 旧串行操作；E 开工先读历史、现役中台及旧限制 |
| `ops/RELAY_TIMING_QUEUE.md` | 4,360 | — | 0 | C 战术时机判定与复验；D 旧队列及已测回执 |
| `ops/research-plans/alter-reply-assumptions.md` | 1,498 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/audit-replay-candidates.md` | 1,021 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/b0-frozen-m1-v3.md` | 1,800 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/check-continuous-plan.md` | 1,050 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/compare-double-visible-handoff.md` | 1,179 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/compare-replay-curriculum.md` | 1,047 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/confirm-and-deploy.md` | 1,038 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/four-dark-public-training-roadmap.md` | 5,546 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/m1-combination-preregistration.md` | 6,602 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/qualify-bomb-defense-window.md` | 1,202 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/route-next-research-ticket.md` | 1,137 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/rule-and-source-triage.md` | 1,113 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/step-a-draw-and-v3.md` | 1,990 | N | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/test-pool-and-retention.md` | 1,095 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/train-contextual-bomb-value.md` | 1,227 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave1-public-policy-value.md` | 5,922 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave10-prompt.md` | 2,032 | N | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave11a.md` | 2,054 | N | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave2-value-belief-policy.md` | 4,713 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave3-compact-leaf-and-residual.md` | 4,078 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave4-prompt-v5.md` | 3,043 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave5-v5-sentinel.md` | 4,303 | — | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave6-pure-and-v6.md` | 3,130 | N | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave8-real-geometry.md` | 2,048 | N | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/research-plans/wave9-poststate.md` | 2,710 | N | 0 | D 历史或待排计划的假设、运行合同与证据，按计划取用 |
| `ops/RESEARCH_PLANS.md` | 10,830 | — | 0 | C 预登记与预算；D 计划索引 |
| `ops/RESEARCH_QUEUE.md` | 7,813 | — | 0 | C 对照与推进条件；D 历史队列顺序 |

| 本轮机械主张 | 执行入口 | 阴性边界 |
| --- | --- | --- |
| 函数行数 | check 调用 agent_lint；只审查新写及触达的函数 | Python、PowerShell、C++ 中 60 通过、61 拒绝 |
| 回执字段 | agent_lint --receipt 和当前票回执 | 缺字段拒绝 |
| 格式 R | agent_lint --receipt | 超长拒绝 |
| 派单 | agent_lint --dispatch 和派单模板样例 | 六行拒绝 |
| 管道 | Bash 脚本、标注 Bash 的代码块 | 无 pipefail 拒绝 |
| 状态／范围工具 | agent_lint 扫描脚本与文档命令 | 隔离解释器调用拒绝 |
| 人谱隐私 | agent_lint --log、--receipt 和 --dispatch | 合成档案模式拒绝；诊断不回显匹配串 |
| 票书锚点 | 票书 brief 的文件行号对开票 baseline | 缺文件、越界引用拒绝 |
| 未验证 | C++ clang-tidy 的度量基于函数体，超长多行签名及宏生成定义未完全覆盖；Bash 是静态单脚本检查，未验证运行时选项传播 |
| 不可删 | 八条红线、训练／推理隔离、CONTINUE 与 junqi-next、progress 字段、state/scope 保护路径、冻结资产及评测方法 |
| 后续 | 阶段 2 指标与因果结论待另票；本表不从零次记录推论文字效用 |

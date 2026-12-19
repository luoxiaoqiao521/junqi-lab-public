# Windows 串行执行记录

**历史文件。** 现役入口是 [CONTINUE](CONTINUE.md)（由 `ops/forward.json` 生成），续跑先 `python tools/runq.py status`；现行做法见 [PRACTICES](PRACTICES.md)。以下保留退役的 `junqi-serial` 合同与复验记录。

项目总览见 [PROJECT_GUIDE.md](../docs/PROJECT_GUIDE.md)。本目录旧 `*.draft.json`、旧 M1 和 Claude 登录脚本不是现役入口，不直接恢复，不修改认证或网络。

新人先用 [接手摘要](HANDOFF.md) 复验最近一份带完整清单的运行。

## 各文件只有一个职责

| 文件 | 职责 |
| --- | --- |
| [CONTINUE.md](CONTINUE.md) | 唯一 `junqi-next`、上一份决定性证据与当前停止门槛。 |
| [progress.json](progress.json) | 只记录本票回执与后继标记；原始历史使用报告和 Git 检索。 |
| [task.json](task.json) | 当前编辑票的实际 Git baseline、精确 allowed 路径及既有未跟踪文件。 |
| [serial.json](serial.json) | 当前可执行票的有限步骤与时限；旧完成计划仅保留为证据。 |
| [serial_worker.py](../tools/serial_worker.py) | 验证合同、执行一个阶段、保存回执，成功后发 `junqi.serial.advance` 事件。 |
| `build/serial/<ticket>-<digest>/` | 每阶段一个 JSON 回执和日志；业务以 passed/blocked 为准，中台 done 只代表命令交付。 |

## 领取、执行、接续

1. 按 [AGENTS](../AGENTS.md) 核对唯一下一票、Git 与执行者。
2. 主控写真实 HEAD 到 task，限定修改路径；准备能检验明确假设的实现与验收。不要把历史题目自动当成新目标。
3. 需要后台执行时，serial 的 ticket/baseline 必须与 task 和当前 HEAD 一致。先预检语法、范围和完整阶段配置，再使用用户指定的 agent-autoloop 技能按实际命令接口触发一次。
4. 后台执行期间前台只读。每阶段限时 1–330 秒，一份计划 1–5 阶段；长实验须在实现中进一步有界，不能借调度器绕过时限。
5. 后继只在当前阶段 passed 且输入指纹一致时自动触发。重复事件复用回执，过期事件忽略，项目级执行锁排斥同时写入。声明 `verdict: true` 的阶段必须输出一条 `JUNQI_VERDICT accepted`；`rejected` 落业务拒绝并停止。重要模型／规则／数据以 `inputs` 绑定项目内相对路径及 SHA256。
6. 全部步骤通过后审查差异与实验含义、保存回执并提交；只登记一个后继。新票准备完成后重新触发，不能沿用旧 baseline 或重发已完成计划。

当前循环的审核官、检查员和逐票验收条件见 [CYCLE_REVIEW.md](CYCLE_REVIEW.md)。首次派发用 `& C:/Users/Admin/.agent-autoloop/app/bin/agent-autoloop.cmd run junqi-serial`。命令依赖活跃合同与当前 HEAD 一致。查看 ticket 对应的本地阶段回执确认验收。

## 断点恢复

1. 查询中台状态和本地回执。使用 `agent-autoloop stop <轮次>` 请求停止，等中台报 `cancelled`，并确认本次任务的子进程均已退出。
2. 从 `build/serial` 定位相同计划键和阶段序号，核对冻结输入与前序成功回执。阶段已执行一部分时，恢复要求原合同含 `resumable: true`，由该阶段脚本验证自己的检查点并保证副作用可复用。
3. 用 `agent-autoloop run junqi-serial --subject junqi-serial --reason "resume:<plan-key>:<index>"` 发出一次显式恢复。前序通过回执直接沿用。中断回执和日志归档为 `<index>.interrupted.json` 与 `<index>.interrupted.log`。同一断点只允许一次恢复尝试，失败后保留现场供检查员判断。

一份有限计划可用 `round` 标示已预审的不同轮次，前一轮的业务结果满足验收才派下一轮。运行到已声明的最后阶段后收口。需要更换研究问题时，由审核官重新检查证据并登记单个合同。

## 只读状态查询与边界

```powershell
git -C D:/junqi-lab status --short
git -C D:/junqi-lab rev-parse HEAD
& C:/Users/Admin/.agent-autoloop/app/bin/agent-autoloop.cmd status --json
```

首次操作按 `C:/Users/Admin/.agent-autoloop/app/skills/agent-autoloop/SKILL.md` 核对 Windows 安装和运行方式，不依赖 PATH 中可能指向 Linux 的同名命令。接单执行者不得自行修改中台规则或权限。

新增代码或门禁按 `tools/check.ps1` 验证，并运行对应研究审计；文档改动按任务范围、链接、事实和 diff 验证。

## 有界研究合同

新研究票在 `serial.json` 的 `research` 字段登记问题、竞争解释、唯一变化、反证以及四种后继条件。工程状态与研究结论分别记账，末阶段输出一行 `JUNQI_RESEARCH supported|refuted|inconclusive|blocked`。候选晋级仍按独立对局的发布合同执行。研究结果只提交分流证据，跨票沿用唯一 `junqi-next`。

[累计预算](research-budget.json)按研究方向预留各票各阶段上限，包含复算。同一预算预留只能绑定一个计划指纹，重试须使用新预留。已提交的上限与旧预留随基线继承。运行回执另记实际耗时。连续两批因相同原因未决且没有新增可判定证据时，停在明确的重开条件。探索池保留状态表达、教师可靠性、样本覆盖等竞争解释，每轮只领取其中一项。

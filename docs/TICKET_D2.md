# 票 D2 `agent-text-audit`（阶段 1）：把面向代理的文字换成可执行检查，再实测哪些文字值得占上下文

背景只读：`AGENTS.md`、`docs/COMPLEXITY_RULES.md`（§2 不得精简）、`docs/PREFLIGHT.md`、`docs/DISPATCH_TEMPLATE.md`、本票。
原则：能由代码判定的规则变成检查，再删文字；只剩代码无法判定的判断。**不新增散文**；反复出现的失误变成测试或 lint。

## 0. 本项目的不可删项（先于一切分类）
- 红线 1–8 与信息隔离条款：即使已有检查，也保留最短表述（检查是第二道防线，红线同时是用户授权记录）。可缩写，不可删。
- 既有约定机制（CONTINUE 与 `junqi-next`、progress 字段、state／scope 门禁、主控保护文件）：只可缩写措辞，改动须用户裁定。
- `docs/decisions.md`、`docs/REPORTS/`、票书是**历史记录**，不是指令：不删，但移出默认阅读路径（见 §2）。

## 1. 盘点（只读，产出表格）
范围：`AGENTS.md`、`docs/*.md`（含 PROJECT_GUIDE、REPORT_INDEX、ENGINEERING_RULES、EVAL_PLAN、COMBAT_PRECEDENCE、TASK_AMENDMENTS、PREFLIGHT、DISPATCH_TEMPLATE、HANDOFF_COORDINATOR、COMPLEXITY_RULES、各计划）、
`ops/*.md` 与 `ops/research-plans/`、`.coreflow/`、全局技能 `~/.claude/skills/{workflow,agent-autoloop}`（只盘点，不改）。
每个文件列字节数、被哪些入口引用（AGENTS／CONTINUE／派单模板／check）、近 30 天是否被工人实际打开（从 Muyu 工人记录统计，只出计数）。
每条主张归入一类：
- **A 复述代码**（代码或类型已表达）→ 删。
- **B 可机械执行** → 先变成 check／lint／测试，通过后删文字。
- **C 不可约判断**（研究方法、怀疑与停票纪律、取舍原则）→ 保留，须精简。
- **D 历史记录**（决定、回执、已结束的票与计划）→ 保留文件，移出默认路径。
- **E 已过时或互相矛盾** → 删，或写入问题卡由主控裁定。

B 类已知候选（先做这些）：单函数 ≤60 行（现为人工）；回执 §6 必含节（做了什么／逐条验收／产物／未确认／耗时内存／所需批准）；格式 R ≤15 行；派单 ≤5 行；
脚本管道须 `set -o pipefail`、`state.py`／`check_scope.py` 不用 `python -I`；回执与日志不得含人谱档案目录下的文件名（按路径模式扫描，不读原谱）；票书引用的文件:行号在开票提交时存在。

## 2. 精简与执行
- B 类逐条落为检查并接入 `tools/check.ps1`（或 `tests/verify/`），每条附一个会失败的负例；通过后删除对应文字。新检查计入复杂度棘轮，须在本票声明增量。
- D2 棘轮预算 +1 工具文件、+236 行，用于七项 lint 及全量入口接线（`tools/check.ps1:1`）。另由主控登记 `c203d44` 的既有 CPU 锁 +1 文件、+52 行。
- 根指令收缩为：红线、信息隔离、停票纪律、单一下一票入口、取舍原则、指向检查的一行索引。目标 `AGENTS.md` ≤4 KB（现 8.9 KB），超出须逐条说明为何是 C 类。
- D 类：`REPORT_INDEX.md`（93 KB）、`decisions.md`（40 KB）不再被默认入口要求通读；给出"现行规则"短表（≤2 KB）与归档索引。
- 不改产品代码（core／observe／belief／strategy／sim／config／web）。

## 3. 盲测消融（本票不做，阶段 2 另票）
阶段 1 只做 §1–§2；盲测设计保留在 `chat-scratch` 草案，待阶段 1 合并后由新鲜代理执行。

## 4. 汇报与收口
- 计分表：每条件 × 任务的中位分、停票命中率、token、用时；哪些文档从未被打开；哪些文字有害、有益、无影响。
- 按预登记规则删除未过线文字；把复现的失误模式变成测试或 lint，**不写新散文**。
- 回执 `docs/REPORTS/d2-agent-text-audit.md`，格式 R；写明哪些红线／约定文字因 §0 保留而未参与删除。

## 纪律
重算力运行（全量 check）一律 `python tools/cpu_lock.py -- <命令>`。不读 data/ 与人谱。

## 范围
允许：`AGENTS.md`（仅缩写，不改红线语义）、`docs/`（非 decisions／BACKLOG）、`ops/*.md`、`ops/research-plans/`、`tools/agent_lint*.py`、`tools/check.ps1`、`tests/`（仅 lint 负例）、`ops/tasks/d2-agent-text-audit.json`、`docs/TICKET_D2.md`。
主控保护文件与全局技能目录只读；需改时写问题卡。禁止产品目录与 `data/`。

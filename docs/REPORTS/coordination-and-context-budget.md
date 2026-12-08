# 协调通道与上下文预算

2026-12-06。分支 `codex/coordination-and-context-budget`，基线 `cbe0945`。本轮使用本机既有 Git、Python 标准库、PowerShell 和构建工具。全程未联网、未下载、未安装依赖、未引入第三方库或外部服务，未改系统或全局配置。

## 交付与验收

| 验收项 | 结果 | 证据 |
| --- | --- | --- |
| 状态生成与漂移检测 | 通过 | 连续两次生成逐字节相同，1,801 字节。正常校验退出 0。故意交换快照的队列顺序后退出 1，随即恢复生成文件。 |
| 四审计自动门禁 | 通过 | `tools/integration.py` 随全量检查运行四个现役策略，每策略 60 局，原始 stdout 逐字节比较。字段篡改与换行篡改均拒绝。 |
| 黄金日志与旧审计 | 通过 | 种子 42 SHA-256 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。四路独立审计 SHA-256 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。 |
| 零产品改动 | 通过 | `git diff --quiet cbe0945 -- strategy/ belief/ core/ observe/ sim/` 退出 0。 |
| 派票模板与索引 | 通过 | 模板引用交接章节并要求核查规格与回执差异。索引覆盖基线的 297 份跟踪回执和本轮 1 份，逐行链接去重后与跟踪集合相等。 |
| 全量检查 | 通过 | PowerShell 7 执行 `tools/check.ps1`，退出 0，218.884 秒。包白名单检查通过，包 2,373,120 字节。完整输出见下文。 |

产物：[状态脚本](../../tools/state.py)、[生成状态](../../ops/state.json)、[自动审计](../../tools/integration.py)、[门禁夹具](../../tests/coordination_audit_test.py)、[派票模板](../DISPATCH_TEMPLATE.md)、[回执索引](../REPORT_INDEX.md)。

### 状态取值与刷新

本地 `refs/heads/main` 给出主线 SHA。Git 的主线第一父链、合并侧与该侧版本化的范围合同给出 C 系列开工基线以来的合并票，C1／C2 保留同一合并提交。更早实验可查回执索引。正在执行的票来自 `ops/task.json`，分支来自 Git，`ops/progress.json` 只提供最近一次已存工作记录。当前它仍指向 C5，快照将其单列为 `progress_checkpoint`。队列按 [BACKLOG 的 P0 标题](../BACKLOG.md#1-p0先确定缺陷的判据再改选着) 排列。

黄金日志由原生模拟生成并取哈希。四路旧审计与 C2 无先验审计按原始二进制 stdout 与对应夹具比较，C5 两臂手数从同四暗规则、种子和策略的实测 `plies` 取出。每次刷新前先用现役代码构建，快照只记录生成时的本地 main 与工作分支。签入快照的同一提交无法内含自身哈希，主控合并并开下一票后须刷新。生成文件原子替换。校验允许 Git 在检出 JSON 时转换 LF、CRLF，两个 JSONL 审计夹具始终逐字节核对。

本轮无先验 C2 的 SHA-256 为 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`。两臂手数为旧旗路 17,877、证据旗路 17,644。四组冻结值的现场实测均一致。

```text
WROTE ops/state.json (1801 bytes)
--write exit=0 seconds=61.431
WROTE ops/state.json (1801 bytes)
--write exit=0 seconds=61.737
regeneration byte-identical sha256=f08d9e8710633b53d648b290491d726a27fd2cc88c0b5216524d54d0c90cc21d
PASS ops/state.json, all four frozen comparisons match
--check exit=0 seconds=61.252
STATE ERROR: ops/state.json is stale; run python -B tools/state.py --write after checking inputs
--check exit=1 seconds=59.180
PASS restored the generated snapshot after testing the stale queue
```

### 门禁正反例

选择 `tools/integration.py`，它已经负责运行原生确定性测试，且可直接捕获未经 PowerShell 或 Python 文本模式转换的 stdout。默认全量和 `--audit-only` 复用同一门禁。先判字节，失败后才解析各策略 JSON，报告变动、缺失和新增字段。仅序列化不同也会拒绝。

```text
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=1.706

decision audit mismatch:
heuristic-2-all: games: expected 60, got 61
negative audit exit=1
```

负例只在内存中修改 `games`。三项独立夹具通过，分别覆盖正确字节、字段差异、只改行尾。前述独立正例耗时 1.706 秒，约 140.7 局／秒。总检中的门禁耗时 1.658 秒，约 144.8 局／秒。

### 索引及已知订正

索引一份 Markdown 一行。日期优先使用回执首部记载，无署日期用 Git 首次纳入日期并加 †。未跟踪的历史报告和回执目录的 JSON、日志、HTML 排除在分母外。C 系列、待办和已知旧结论人工回读后列出订正链接，长尾由原文结果句及数值摘录建立索引。18 行有后续来源或适用口径，280 行仍标为「未追核」。

已明确标注 C1 审计舍入单元格、C4a 的 F2 与 A01−A00 区间及工时混引、C5 的撞雷军衔与符号一致率边界、C5b 的不确定性因果外推与真值判定边界。交接说明 §2 和 §8 同步订正 F2 的旧转述。不亮旗 A01−A00 是 [0.00, 0.00]pp，F2 为 [−1.56, +1.56]pp。可选槽位先验的归属订正为 C4a。待办 P3-4 与 P3-10 登记已补的索引和门禁，P2-5 的完整实验库留待后续。依据见[待办审计](backlog-audit.md)和 [C4a §不亮旗主实验](c4a-prior-and-cost.md#不亮旗主实验)。

## 可交给清理票的 ops 入口

基线顶层 Git 树有 17 项，包括 16 个文件和 `research-plans/`。以下仅登记，原入口均保留。

| 候选 | 建议边界 |
| --- | --- |
| `ops/HANDOFF.md`、`ops/README.md` | 将面向协调方的当前状态、排期和回执指引改成统一指针。README 的本机串行执行操作仍有独立用途。 |
| `ops/CONTINUE.md` | 已把排期指向 BACKLOG。清理票确认 AGENTS 和现有脚本的引用后，可压成兼容指针。 |
| `ops/RESEARCH_QUEUE.md`、`ops/BOOK_TACTICS_QUEUE.md`、`ops/RELAY_TIMING_QUEUE.md`、`ops/RESEARCH_PLANS.md` | 退出现役派票入口，保留历史前置条件和证据链接。未做事项经核查后再登记进 BACKLOG。 |
| `ops/CYCLE_REVIEW.md`、`ops/MVP_SKILL.md`、`ops/junqi-midgame-takeover-task.md` | 清点引用后标为历史参考。 |
| `ops/task.json`、`ops/progress.json`、`ops/serial.json`、`ops/research-budget.json`、`ops/cycle-run-manifest.json` | 保留范围、进度输入和执行证据契约。若后续要合并协议，先核对读写者和历史重放。 |

## 实测、未确认与批准

首次总检与状态探针发生可执行文件占用冲突，等待进程结束后重跑。Windows PowerShell 随后因本机找不到 `Get-FileHash` 停止，改用已安装的 PowerShell 7 通过全量检查。成功输出保留了本机构建环境的 `vswhere.exe` 查找提示。

峰值内存未测。真实浏览器视觉验收、QQ 兼容性和独立拓扑仍未验证。工作限于原有冻结探针和工程门禁。由主控决定是否合并，本票无需新增批准。

**本次删除了什么**：从协调说明中去掉旧的手动四审计管线、已失效的「尚无自动检查」提示和重复转发五条历史教训的要求。没有删除文件或产品逻辑。

## 全量 check 完整输出

```text
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
core_smoke.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
mvp_core.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
decision_tie_audit.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
c2_evidence_tests.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
full_information_bench.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
full_information_endgame_bench.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
c5b_review_fixtures.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
main.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
header_probe.cpp
PASS public last flag, hidden flag, remaining enemy and draw priority
PASS mutual marshals: both flags revealed only in the enabled profile, next seat and undo
PASS flag routes: dark headquarters, no rank leak, last bomb, mines and last-mover lock
PASS selfplay temporary blockage, permanent retirement, flag priority and team score
PASS last-mover flag race: marshal or engineer wins by acting first; flag before cap
PASS last-mover mutual collisions: 8 cases with equal ranks and bomb, all surviving-partner combinations
PASS last-mover flag priority: 8 cases distinguish last enemy flag from a single seat exit
PASS last-mover ranks and mines: two rank contacts, friendly trap, legal enemy collision, engineer releases trap
PASS pictured graph and bottom/rail gate: four seats, 10 movable ranks, 120 ordinary stations, 80 HQ entries and exhaustion controls, camp/rail cuts, blocked engineer and post-retirement route
PASS relay paired trajectories: 24 no-trigger, 24 same-fallback, 24 receiver overrides
PASS relay actual turn: skip, opener acts again, receiver regains choice
PASS relay settlement: receiver retires and team wins; early draw and cutoff do not call selector
PASS relay invalid override rejected
PASS relay hidden-world boundary: same public history and ordered actions
PASS public relay screen: two hidden worlds, new, blocked, earlier detour, engineer only, unknown mobility
PASS public relay replies: identical opener, one still available, one blocked, one target withdrew
PASS layouts: 10000 seeds; topology invariants; collision survivor
PASS single-seat contract: elimination, team score, truncation, hidden-layout invariance
PASS partner corridor and intervening-enemy counterexample
PASS camp cutoff: column=1 rank_case=ordinary target_moves_seal=4 target_moves_press=5
PASS camp cutoff: column=1 rank_case=engineer target_moves_seal=72 target_moves_press=73
PASS camp cutoff: column=2 rank_case=ordinary target_moves_seal=10 target_moves_press=11
PASS camp cutoff: column=2 rank_case=engineer target_moves_seal=74 target_moves_press=75
PASS closed mine pattern and open-route counterexample
PASS identity visibility: four viewers, public flag, two ally groups, four worlds
PASS 69-ply clock: quiet and three collision classes, two reset modes
PASS terminal priority, invalid move, flag and external cutoff
PASS empty-wing travel and blockers, state identity, north-south team dependency
PASS single-dark profile: both wings, private opponents, both flag directions, no-move loss
PASS true/decoy HQ with and without a legal reply; same-rank masks before contact
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.58473
C2 evidence fixtures ruleset-selfplay.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
C2 evidence fixtures ruleset-selfplay-reveal.json
PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score
PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots=144
PASS full configuration exposes ally and enemy ranks, bright only reveals the public flag
PASS route and threat controls for visible, concealed and captured flag
PASS known answers: win=1 ply, loss=2 plies, draw=1 ply, native quiet limit 70
PASS table on/off, forward/reverse, actual table hits=1724, unresolved budget and 7-piece guards
PASS SouthNorth one-on-one exchanges=6
PASS C5 frozen lost wins 1-0 (52->51) and 1-3 (22->21)
PASS C5b hidden substitution planning/keys 16/16, truth-positive controls 16/16
PASS C5b independent gap, planning and uncertainty, mine roles and residual, oracle gate
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-04ba0538-d3e3-4c1a-9f79-d188dffb8c2b
PV tactical sacrifice=1 retaliate=1 probe=1 quiet=0
PV tactical sacrifice=1 retaliate=0 probe=1 quiet=0.5
PV tactical sacrifice=0 retaliate=1 probe=0 quiet=0.5
PV tactical sacrifice=0 retaliate=0 probe=0.5 quiet=0.5
PASS public reply counterexamples branches=8 plies=81
PV expression 00 p=0.926709 vs=0.000188556 v=0.0332919 linear_p=0.472713 vs=0.501203
PV expression 01 p=0.999246 vs=0.000534075 v=0.955612 linear_p=0.512784 vs=0.461706
PV expression 10 p=0.999158 vs=0.000570447 v=0.953644 linear_p=0.492967 vs=0.480538
PV expression 11 p=0.926334 vs=0.000188424 v=0.0332688 linear_p=0.469529 vs=0.504551
PASS expression heldout_rank=4/4 linear_rank=2/4 value_rmse=0.0397944 linear_value_rmse=0.5
PASS public clock model encoding=JQPV0002 same legal moves different counter
PASS JQPV0003 action interaction reversed preferences, central square, rank update and reload
PASS public target context encoding=JQPV0004 channels=32 prior legal retained
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.90508
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-04ba0538-d3e3-4c1a-9f79-d188dffb8c2b\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-04ba0538-d3e3-4c1a-9f79-d188dffb8c2b\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=4.067566
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=E50BCB963F258AD291C6B9DE63831BA479C56DAD8026583A521F70481DF42360
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
layout.cpp
rules.cpp
state.cpp
hypothesis_archive.cpp
正在生成代码...
PASS hypothesis public reveal, rail turns, prior moves, control, isolation and rank inventory
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
layout.cpp
rules.cpp
state.cpp
deadline_opening.cpp
正在生成代码...
PASS hypothesis teacher export games=8 roots=16 rollouts=16 unscored=0 labels=85
REPLAY PASS plies=599 result=3
PASS heuristic deterministic/legal replay and tampered explanation rejection
PASS versioned heuristics in full and dark simulation and replay, including wrong-version rejection
PASS isolated review taxonomy export, matching prior and tamper rejection
PASS flag route with marshal reveal, deterministic replay, review export and tampered score rejection
PASS deterministic JSONL, overwrite rejection, 9 corruption/incomplete/version cases
golden_seed42_sha256=cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=1.658
integration_seconds=13.262
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2373120; hard limit=100000000; remaining=97626880
PASS dependency/include closure, file line budget, package whitelist; files=551 lines=66522 bytes=2373120
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.071s

OK
PASS task scope coordination-channel-and-context-budget; changed paths=15
CHECK PASS elapsed_seconds=218.8836517
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

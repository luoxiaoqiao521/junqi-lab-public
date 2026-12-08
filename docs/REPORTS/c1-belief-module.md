# C1 公开证据层迁移

2026-12-06，`codex/c1-extract-belief-module`，基线 `5d1af96` 加开票工作树。

## 实现与接口

- `belief/` 的六个头文件承接公开走法与碰撞证据、库存匹配、战损账本和增量历史。共享断言 `expect_value` 移至 `core/expect.h`，保持原命名空间和调用签名。
- `PublicEvidenceHistory` 接收 `Observation`。`sim/public_reply_history.h` 的 `PublicReplyHistory` 保留原裁判调用接口，投影公共视角，并把 `StepInfo.exit_reason` 中的旗移除原因转成按席位编号的位掩码，连同走法和碰撞结果传给账本。
- `sim/replay.h` 和 `sim/public_threat_evidence.h` 保留裁判相关入口。`sim/public_flag_reply.h` 改引库存头。原先捕获账本里名为 `Result` 的局部别名违反票据的词项检查，搬移时直接使用 `CaptureCompatibility`，枚举及分支原样保留。
- 工程检查将 `belief/` 纳入原来的依赖闭包与文件行数检查，构建逐个探测六个头文件。`docs/ENGINEERING_RULES.md` §1 和 `docs/decisions.md` 记录了依赖方向与接口。

## 本次删除

- 删除 `sim/rank_inventory.h` 和 `sim/capture_ledger.h`。
- 删除回放头中的旧断言以及已迁移的掩码、开局布局约束、开局接触与幸存子跟踪定义。删除公开威胁头中的已迁移原语，以及裁判历史头内曾内嵌的公开历史实现。

## 验收

| 项 | 结果 | 证据 |
| --- | --- | --- |
| A1 六个信念头及两个旧文件删除 | 通过 | Git 差异和文件存在性。 |
| A2 依赖闭包 | 通过 | `tools/check_engineering.py` 通过。补充遍历从 `belief/`、`strategy/` 出发共到达 19 个仓库文件，检查了直接包含白名单和 `sim/` 子路径。 |
| A3 禁止词项 | 通过 | `rg` 全文扫描无命中，命令与退出码见下。 |
| A4 头文件自包含 | 通过 | `tools/build.ps1` 逐个包含并用 `/Zs /W4 /WX` 编译 63 个头，含六个信念头。 |
| A5 全量构建 | 通过 | 四个目标和所有头探针在 MSVC `/W4 /WX` 下通过，编译器警告 0。 |
| A6 两组冒烟 | 通过 | `core_smoke` 与 `mvp_core` 退出码均为 0，完整输出见附录。 |
| A7 黄金日志 | 通过 | 种子 42，迁移前后 1,425,470 字节相同，SHA-256 与 `tests/golden_seed42.sha256` 相同。 |
| A8 决策审计 | 通过 | 四种策略各 60 局，重跑的四行 JSON 与已核准的完整基准逐字节相同。 |
| A9 换隐藏真值 | 通过 | 不亮旗和亮旗各测左敌、右敌、搭档暗子置换，各 16/16。两档各有本席私牌阳性对照 16/16。 |
| A10 全量检查 | 通过 | PowerShell 7.7 运行 `tools/check.ps1` 退出 0，脚本耗时 166.912 秒，完整输出见附录。 |
| A11 层序与接口记录 | 通过 | 工程纪律 §1 与决策条目已核对。 |
| A12 体量预算 | 通过 | 产品及门禁净增 68 行，文件行数由工程门禁验证，新增和迁移函数均在 60 行内。 |
| A13 删除清单 | 通过 | 见本次删除。 |
| A14 `visible_intercept` 错位登记 | 通过 | 见已知差异，留给 C2 的棋手接口工作复核。 |

### A3 原始命令

```powershell
rg -n 'State|StateView|StepInfo|ExitReason|Result|IdentityVisibility|Json|DecisionScorer|SeatDecision|SimulationPolicy' belief
# stdout 和 stderr 均为空，退出码 1
```

### A7、A8 与 A9 复现条件

- A7 用迁移前与迁移后的 `junqi.exe simulate 42 <日志> config/ruleset.json config/observation.json` 生成文件。逐字节相等，SHA-256 为 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。全量检查独立重放黄金日志并复核该哈希。
- A8 用 `decision_tie_audit.exe config/ruleset-selfplay.json <策略> 60`。按 `random`、`heuristic-all`、`heuristic-2-all`、`flag-route` 顺序直接拼接四条命令的 stdout。基线原可执行文件与迁移前从工作树重新编译的可执行文件已经过逐字节独立复核。迁移前后的基准和输出均为 2,399 字节，SHA-256 为 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`。已复核 Git 暂存和检出的字节。[四行基准](../review_inputs/c1-audit-baseline.jsonl) · [决策审计 §2](decision-audit-and-architecture-correction.md#2-实测结果)
- A9 用 MSVC 重新编译 `tests/b0_m1_anchor.cpp`，调用 `gate <规则> <冻结候选模型>`。对照固定布局种子及共同的八手公开前缀，检查分席输入、合法着顺序、同输入上的预测指纹与实选。该门禁使用固定步数，无墙钟预算。另用合成真假本营两例核对旗移除位掩码，结算前两例的旗与排长均相容，结算后分别确认和排除旗。

```text
ruleset-selfplay.json {"left_enemy":16,"ally":16,"right_enemy":16,"own_positive":16}
ruleset-selfplay-reveal.json {"left_enemy":16,"ally":16,"right_enemy":16,"own_positive":16}
PASS public flag-removal mask: actual flag and decoy HQ
```

### A12 产品与门禁差异

`git diff --cached --stat -- belief core sim tools` 识别两处文件迁移。最长的信念头为 322 行。旧版 `replay()` 为 79 行，原函数逐字保留。

```text
 {sim => belief}/capture_ledger.h           |  27 ++---
 belief/collision.h                         |  96 ++++++++++++++++++
 belief/contacts.h                          |  76 ++++++++++++++
 belief/evidence.h                          |  95 ++++++++++++++++++
 sim/rank_inventory.h => belief/inventory.h |   5 +-
 belief/public_history.h                    | 117 ++++++++++++++++++++++
 core/expect.h                              |   6 ++
 sim/public_flag_reply.h                    |   2 +-
 sim/public_reply_history.h                 | 121 +++--------------------
 sim/public_threat_evidence.h               |  92 +----------------
 sim/replay.h                               | 153 +----------------------------
 tools/build.ps1                            |   4 +-
 tools/check_engineering.py                 |   4 +-
 13 files changed, 433 insertions(+), 365 deletions(-)
```

## 已知差异、批准和实测

- `visible_intercept` 使用 `score_move` 和 `public_flag_finish`，属于策略提名，目前仍在 `sim/public_threat_evidence.h`。迁往棋手层的接口归属留给 C2 复核。QQ 兼容性、实际浏览器视觉效果和独立拓扑验证仍待核实。
- 协调方已订正依据回执的舍入表格，确认 A8 采用完整基准，并更新现役 C1 范围元数据。C1 迁移无需额外批准。
- 第一次用 Windows PowerShell 子进程运行全量检查，构建和冒烟通过，随后因 `Get-FileHash` 未解析而退出 1。切换至当前 PowerShell 7.7 后全量通过。附录的 `vswhere.exe` 行来自 MSVC 环境初始化，构建、头探针和直接消费方的 11 个额外编译探针均通过。
- 四路决策审计共 240 局、94,623 个决策，耗时 1.406 秒，吞吐 170.70 局/秒。换隐藏真值门禁连编译耗时 8.354 秒。峰值内存未测。

## 产物路径

- 代码和编译门禁位于 `belief/`、`core/expect.h`、`sim/`、`tools/build.ps1`、`tools/check_engineering.py`。
- 审计基准为 `docs/review_inputs/c1-audit-baseline.jsonl`。本地原始验证证据位于 `build/c1-belief-module/`，含两次检查输出、合成黄金日志、审计和隔离输出。完整成功检查输出见下。

## check 完整输出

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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.37998
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-6d533780-f06d-482d-8598-fda8860461a4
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.87364
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-6d533780-f06d-482d-8598-fda8860461a4\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-6d533780-f06d-482d-8598-fda8860461a4\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.6042697
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=9BB7C9B5CB79BE70C1CF51EC4400412A3243BC8FD25B386F970373F7877FDCC6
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
PASS flag route with marshal reveal, deterministic replay, review export and tampered score rejection
PASS deterministic JSONL, overwrite rejection, 9 corruption/incomplete/version cases
golden_seed42_sha256=cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d
integration_seconds=8.653
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2310218; hard limit=100000000; remaining=97689782
PASS dependency/include closure, file line budget, package whitelist; files=541 lines=64674 bytes=2310218
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.064s

OK
warning: in the working copy of 'docs/PIECE_ECONOMY_BACKLOG.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'ops/CONTINUE.md', LF will be replaced by CRLF the next time Git touches it
PASS task scope c1-extract-belief-module; changed paths=29
CHECK PASS elapsed_seconds=166.9121657
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

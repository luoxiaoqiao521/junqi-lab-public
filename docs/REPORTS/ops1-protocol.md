# OPS1 回执

实施提交 `845df92`，夹具迁移提交 `822e7d4`，分支 `codex/ops1-protocol`，票基线 `1dc10a0`。

- 将现役范围声明迁至 `ops/tasks/ops1-token-lean-protocol.json`，移除原 `ops/task.json`。范围检查、状态工具、全量检查和既有串行工具使用每票声明。状态工具仍能从旧提交读回历史范围。
- 范围检查硬拒四个主控文件的显式声明与实际修改。即使票允许整个 `docs/` 或 `ops/`，主控文件仍受保护。
- 把 10 个原编译目标迁至 `tools/build_targets/`。构建器从文件名取产物名，从内容取源码路径。临时新增探针目标无需改动构建器即可生成。
- `tools/frozen_gates.py` 逐项返回 C1 四策略、C2 与 P0-3b 的审计和原生夹具、seed 42 黄金日志结果。`tests/verify/ops1.py` 用退出码与末行 JSON 报告 OPS1 的六项验收证据。
- `tools/worktree_assets.py` 通过 `ops/worktree-assets.json` 校验资产并复制到其他本机工作树。按主控裁定设置副本只读属性，拒绝内容不同的现有文件。源与副本在操作前后均经 SHA-256 校验。
- `docs/DISPATCH_TEMPLATE.md` 给出 4 行派单和 5 行格式 R 模板。OPS1 的范围 ID 保留原声明的 `ops1-token-lean-protocol`，验证入口依票为 `ops1.py`。

## A4 可执行文件比较

在同一个临时工作树使用原构建器和迁移后的构建器重建。按 PE 布局定位并清零 COFF 文件头与 IMAGE_DEBUG_DIRECTORY 的 `TimeDateStamp` 字段后，10 个原产物逐字节相同。各文件长度一致。额外的 `ops1_discovery_probe.target` 生成第 11 个可执行文件，探针目标随临时工作树清理。

| 可执行文件 | 字节 | 消除时间戳后的 SHA-256 |
| --- | ---: | --- |
| `c2_evidence_tests.exe` | 392192 | `b09816581b36dbd16b1c66c384f25067b7a0fa70bb7c8184c8aca64e64008374` |
| `c5b_review_fixtures.exe` | 407552 | `5d15e7574014d0f177baabf70d1f5384d523f463f448ead190461738977f8f55` |
| `core_smoke.exe` | 546816 | `9e0053cdb3ac34916c32a4321995e10f3ffb55d066061710fc936c3a667b39d9` |
| `decision_tie_audit.exe` | 403968 | `a104aa2f1130e5e208ec353df6162fec890c6d6f0ab138be5a024cb4cd352357` |
| `full_information_bench.exe` | 410624 | `2cf779fc9effb4e54206830aa0c780a4cc865ada1427f65e32bb680f0c598d44` |
| `full_information_endgame_bench.exe` | 388096 | `9220065f455c03960d9143db5f97eed218c6616f73baea1ce3221d7de4041fe4` |
| `junqi.exe` | 899072 | `2d78a3847e3d711a42d82f5f81bdb39f3b1f5b0d36d3cb694f512a41859137ad` |
| `mvp_core.exe` | 410112 | `8482cb0f443301e24b9039684013a9cf91b0a3778d2d9d0f70d2fdbb7f0b6377` |
| `p0_3_conversion.exe` | 517632 | `0ff768941bc4ca7d1758410aaff920565c7f8ad9d755573ddb706504885b4c53` |
| `p0_3b_certified_win.exe` | 512512 | `32553065750c8ba1eddf7ab5c613599aabf03e2106b4d7fb19a8a870a44d34ab` |

## 范围与回归

状态工具对原有 16 条已合并票的重建结果与既有快照一致。状态夹具 10/10 通过。首轮全量检查发现串行派单夹具仍写旧路径，因此在验证后续阶段参数前触发文件缺失。该夹具现使用 `ops/tasks/fixture.json`，串行回归 10/10 通过。范围声明只迁移路径，文件内容逐字节相同。原工作树的三处既有未跟踪文件保留。

`frozen_gates()` 正例逐项通过。反例仅在临时目录复制 C1 基准并把 random 行的 `games` 从 60 改为 61，触发 `C1-baseline` 与 `C1-random` 失败。原 C1 文件保持不变。范围反例对四个主控文件分别检查显式声明与宽目录下的未提交修改，共 8 个拒绝用例。

## 验收记录

| 编号 | 判定 | 证据 |
| --- | --- | --- |
| A1 | 通过 | `python -B tests/verify/ops1.py` 退出 0。末行 JSON 的六项均为通过，合计 262.189 秒。 |
| A2 | 通过 | 冻结门禁正例 11/11。损坏 C1 random 基准的一行后，基准完整性与 random 逐字节比较均报错。 |
| A3 | 通过 | 两票正常范围检查通过。四个主控文件的 8 个负例均退出 1。 |
| A4 | 通过 | 10 个现役可执行文件除 PE 时间戳外逐字节相同。新增目标探针编译通过。全量检查退出 0，249.538 秒。 |
| A5 | 通过 | 临时工作树构建通过，冻结门禁 11/11（114.551 秒）。23 份副本合计 697396 字节，写入句柄全部被拒。四席对局自然终局并完整退出。赛后重新核验哈希，目录和 Git 工作树登记已清理。 |
| A6 | 通过 | 与票基线相比，八个产品目录和四个主控专用文件均为零 diff。 |

冻结哈希分别为 C1 `f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910`、C2 `5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6`、P0-3b `a14d1b9a2d5154e21c842bb5b24d9c42c6c858e7b61ed7cc15a5bb9375f34281`、黄金日志 `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d`。`flag-route` 17,877 手，`flag-route-evidence` 17,644 手。

临时工作树用不亮旗规则和种子 42 实测两席 `flag-route` 对两席冻结 v3。221 手后因 `team_eliminated` 自然终局，队伍 1 获胜，四席决策数为 [54, 54, 56, 57]。耗时 1.975 秒，约 111.9 手/秒。公开事件序列 SHA-256 为 `3b30d6a2067c8071783d01614c71358fd63dc653077ee158b074493441eccec8`。峰值内存未测。

浏览器实机验收、QQ 兼容性及拓扑独立核验仍未验证。基准和新构建均出现 `vswhere.exe` 查找提示，编译与门禁均执行通过。只读副本方案已由主控裁定，合并由主控复核。

## 全量检查的完整输出

命令为 `pwsh -NoProfile -File tools/check.ps1 -Ticket ops1-token-lean-protocol`。

```text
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
c5b_review_fixtures.cpp
正在生成代码...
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
decision_tie_audit.cpp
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
main.cpp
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
p0_3_conversion.cpp
正在生成代码...
'vswhere.exe' is not recognized as an internal or external command,
operable program or batch file.
board.cpp
rules.cpp
state.cpp
layout.cpp
p0_3b_certified_win.cpp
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
PASS config, moves, combat, isolation, invalid, undo; 100 seeds x2; plies=67059 results=0,30,29,41,0, seconds=3.56732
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
PASS P0-3 counter_loss_after_window
PASS P0-3 draw_after_window
PASS P0-3 truncated_after_window
PASS P0-3 last_mover_vs_pinned_flag, W2a projections, no-window win/loss, public oracle teams
PASS P0-3 hidden swaps 16/16; truth-reading controls 16/16
PASS P0-3b hidden swaps 16/16; truth-injecting controls 16/16; collision and quiet public prefix
PASS T1 hidden swaps 16/16; truth-injecting controls 16/16; collision and quiet public prefix
PASS T1 hidden swaps 16/16; truth-injecting controls 16/16; collision and quiet public prefix
Public policy/value artifacts: C:\Users\Admin\AppData\Local\Temp\junqi-pv-64182746-e6e9-43b1-b9fb-3afafbb6bcd5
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
PASS public policy/value encoding=JQPV0001 seed=41019 rate=0.01 params=100067 bytes=400304 rules=15778999096998139615 training_roots=6 heldout_roots=4 epochs=4000 updates=16500 terminal_updates=500 cutoff_updates=0 seconds=1.87763
seed=85927 plies=613 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-64182746-e6e9-43b1-b9fb-3afafbb6bcd5\dev-85927.jsonl
seed=85931 plies=704 result=3 log=C:\Users\Admin\AppData\Local\Temp\junqi-pv-64182746-e6e9-43b1-b9fb-3afafbb6bcd5\dev-85931.jsonl
PASS JQPV0002 clock replay compared=128
PASS JQPV0003 action replay compared=128 legal list retained
PASS late public model overflow rejected with zero stdout bytes
PASS strict public replay sources=2 scored=256 repeat=256 seconds=3.7766523
Public policy/value model_sha256=2A6F251967E73454A76AC6A64BA395D8033A159B0E61601E518F64A66EB8B850 engine_sha256=11B094D615A5798FD9C83251651ADA192BAF20BE880B05DAC22096BED266E442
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
PASS C1 decision audits byte-identical policies=4 games=240 sha256=f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910 seconds=1.574
integration_seconds=13.255
PASS web logic: review navigation, hidden views, strict JGS import, selfplay settlement and rejected input
Package bytes=2396160; hard limit=100000000; remaining=97603840
PASS dependency/include closure, file line budget, package whitelist; files=477 lines=59083 bytes=2396160
Function <=60 lines: manual review of new functions; lexical scan not a proof. Task additions tracked by M1/M2/M3 source scripts. Runtime isolation separately tested.
PASS nested forbidden-include rejection
..........
----------------------------------------------------------------------
Ran 10 tests in 0.065s

OK
PASS task scope ops1-token-lean-protocol; changed paths=35
CHECK PASS elapsed_seconds=249.5380257
UNVERIFIED: actual browser visual acceptance, QQ compatibility, independent topology. No inference/search/playing-strength claims.
```

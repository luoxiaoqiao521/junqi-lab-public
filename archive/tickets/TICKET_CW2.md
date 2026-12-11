# 票 CW2 `cw2-default-entries`：默认入口改为顺时针（票书格式 2）

用户 2026-12-11 裁定本游戏顺时针行棋；CW 已加入三个顺时针档并证明与逆时针镜像逐事件等价（`archive/reports/cw-clockwise-profile.md`）。本票把面向练习和新实验的默认入口切到顺时针档，逆时针档、黄金日志与回归关卡保持不变。不改任何棋手的选着逻辑。

## 依据

- 练习启动器按模式在两个逆时针档之间选「$rulesPath=Join-Path $root $(if($practice){'config\ruleset-selfplay.json'}else{'config\ruleset.json'})」：`start-mvp.ps1:45`。
- 启动器的 QQ 归档模式已在运行目录里派生顺时针档「$rules.experimental.'turn.order'='cw'」：`start-mvp.ps1:58-66`。
- 打包只复制两个逆时针档「foreach($f in @('ruleset.json','ruleset-selfplay.json','observation.json'))」：`tools/package.ps1:6`；工程检查的打包白名单与之一致「allowed={'junqi.exe','config/ruleset.json','config/ruleset-selfplay.json','config/observation.json',」：`tools/check_engineering.py:27`。
- 练习梯生成按关卡固定读逆时针档「const auto path=custom ? doc.at("rules").str() : second ? "config/ruleset-selfplay.json" : "config/ruleset.json";」：`sim/ladder.h:250`。
- arena 命令行没有规则档参数「parser.add_argument("--seats", choices=PLAYERS, nargs=4, default=["first-legal", "flag-route"] * 2)」：`tools/arena_runner.py:247-251`。
- 顺时针档已存在且只在方向与证据说明上不同「"turn.order": "cw",」：`config/ruleset-selfplay-cw.json:25`。
- 四席两队，对家同队「return seat & 1;」：`core/types.h:25`。
- 原生打印 默认入口的全库调用方搜索（命令与结果，主控 2026-12-11）：`build/cw2/caller-search.txt`。其中练习梯第 2 关的独立回归 `tests/w1b/verify.py` 与 `tests/lad/verify.py` 经默认档调用；十余个旧工具导入 `tools/arena_runner.py` 的 `run_match` 函数而不是命令行，本票只改命令行缺省，`run_match` 的签名与缺省不动。

## 待测

- 练习梯第 1、2 关的生成默认值同时被回归关卡使用的程度：第 0 步查清 `check.ps1` 与 `tests/lad` 的调用方式；若关卡依赖默认值，关卡改为显式传逆时针档（保持逐字节不变），练习生成的默认值才改为顺时针。
- 发布包大小增加：多带三个配置文件，打包后报告字节数（硬限 100 MB）。
- 网页对顺时针回放的显示（行动顺序、下家／上家标注）：第 0 步核对网页是否只按记录的行动席显示；若有按逆时针写死的提示文字，停在段边界交问题卡。

## 设计选择

- 不改 `config/ruleset.json` 与 `config/ruleset-selfplay.json` 本身：它们承载黄金日志、C1 审计与历史面板，改了就失去对照。切换靠入口改为读 `*-cw.json`。
- 启动器增加 `-Direction cw|ccw` 参数，缺省 `cw`；逆时针只在显式要求时使用，并在运行目录写明。
- arena 命令行增加 `--rules` 参数，缺省顺时针档。
- 机械检查（采纳 CW 工人建议）：工程检查断言默认练习启动生成的规则头部 `turn.order` 为 `cw`，并另跑一次显式 `-Direction ccw` 的对照；`docs/PREFLIGHT.md` 登记所有入口与打包白名单的锚点。

## 约束

须守 C09、C12、C13（arena 与评测入口：不改冻结 v3、不动封存表、旧无记忆棋手不作棋力排名）。逆时针的黄金日志、C1 审计、练习梯回归关卡逐字节不变。规则核心不改。

## 做什么

1. 第 0 步：核对依据，查清上面三个待测项，冲突一次列全。
2. 启动器：`-Direction` 参数与缺省顺时针；练习模式读 `config/ruleset-selfplay-cw.json`，普通模式读 `config/ruleset-cw.json`；QQ 归档模式行为不变。
3. 打包与白名单：加入三个顺时针档；白名单同步。
4. 练习梯：生成默认改读顺时针档；回归关卡显式传逆时针档。
5. arena：`--rules` 参数，缺省顺时针档。
6. 检查：工程检查加默认方向断言与显式逆时针对照；PREFLIGHT 登记入口锚点。
7. 冒烟：顺时针缺省启动练习一局、生成练习梯第 1、2 关各 100 题、arena 一局，全部成功且头部为 `cw`。

## 验收（预登记）
1. 默认练习启动、练习梯生成、arena 的规则头部均为 `cw`；显式逆时针对照仍可运行且头部为 `ccw`。
2. 逆时针黄金日志、C1 审计、练习梯回归关卡逐字节不变。
3. 打包通过白名单与大小限制。
4. 带票 Fast 与全量检查退出 0；未通过须按格式 R 写复盘。

## 结构变化
- 关键席：方向改变后下家与上家对调，由规则档与 `next_seat` 决定，本票不改；冒烟局记录行动顺序以确认。
- 淘汰席、碰撞／吃子／亮旗：规则核心不改，CW 的镜像夹具已覆盖。
- 缓存冷／热：不引入缓存。

## 门的盲区
- 默认方向断言：抓住入口读错档；抓不住将来新增的入口（由 PREFLIGHT 登记约束）。
- 冒烟：证明能跑，不证明顺时针下的棋力；棋力在顺时针档的面板重跑另票。

## 范围
`start-mvp.ps1`、`README.md`、`tools/package.ps1`、`tools/check_engineering.py`、`tools/arena_runner.py`、`sim/ladder.h`、`tests/lad`、`tests/w1b`（只在两处调用中显式传逆时针档，输出逐字节不变；主控补充 2026-12-11）、`tests/cw2`、`docs/PREFLIGHT.md`、`tests/verify/cw2-default-entries.py`、`docs/TICKET_CW2.md`、`docs/REPORTS/cw2-default-entries.md`、`ops/tasks/cw2-default-entries.json`。
重算经 `python tools/cpu_lock.py -- <命令>`；RT 第一段可能占锁，排队即可。

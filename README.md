# 军棋研究台 · 离线MVP

这是支持四人四暗、双明、全明和南北单挑暗棋的离线实验对局及回放工具。实验规则尚未通过 QQ 电脑端兼容性验证。

源码仓库内，接手或审查从 [项目结构与接手指南](docs/PROJECT_GUIDE.md) 开始：模块、数据流、学习器、真人资料、证据边界、已知不足和新窗口提示词集中在这里。执行前仍须读 [AGENTS.md](AGENTS.md)，唯一下一票见 [ops/CONTINUE.md](ops/CONTINUE.md) 末尾。这些开发文档不随运行包分发。

## 直接试跑
发布目录在源码仓库的 `dist\junqi-mvp`。双击其中 `Start-MVP.cmd`，生成种子 42 的夺旗练习局并由核心重放，再在默认浏览器打开复盘。
也可直接打开 `web/index.html` 查看随包合成示例，不运行命令行。
播放器支持播放／暂停、前后步、首尾、拖动进度、四座位视角和全明复盘。点兵力走势可跳到对应手，点“落子前的棋手视角”会切到当事席并把走势限制在该帧。点“回到原着”复核实际结果。数值采用在盘子数，按座显示当前视角可见的功能子和可动性。

网页的“打开本机棋谱”读取 JSONL。旧棋谱可直接查看走势和交战，需要补算可走棋子数、被堵数和可见旗口路线时，用 `junqi.exe review game.jsonl review.jsonl` 生成新文件再打开。把真人 `.jgs` 拖到发布目录的 `Start-MVP.cmd` 即可运行。也可用命令打开：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start-mvp.ps1 -ArchiveFile 'D:\Replays\game.jgs'
```

JGS 入口校验走子、碰撞、亮旗和原谱状态，按原谱的跳过、退场、退出及结束事件逐步重建。页面同时显示走棋手数与原谱序号。未解码的结束原因保留原始码；遇到结构损坏、陌生事件类型或规则冲突时会报出记录位置。输入文件留在原位置。

## 自选种子与命令行
发布目录PowerShell：`powershell -NoProfile -File .\start-mvp.ps1 -Seed 123`。
练习和普通模拟默认顺时针。历史逆时针模拟可加 `-Direction ccw`，归档模式按各自的档案规则运行。
不打开浏览器：增加 `-NoOpen`。
手动生成：`.\junqi.exe simulate 123 game.jsonl config/ruleset-cw.json config/observation.json`。
重放校验：`.\junqi.exe replay game.jsonl`；已有输出路径会被拒绝，不覆盖原文件。
运行日志与回放保存在 `%LOCALAPPDATA%\JunqiLab\runs`；超过30份提示自行归档，不自动删除。
完整日志含参赛方的真实布局，请仅在本机复盘。棋手按当前规则提供的观察落子，播放器的研究全明按钮只影响复盘显示。

南北单挑：`pwsh -NoProfile -File .\start-mvp.ps1 -Mode single-dark -Seed 123`。命令行也可把 `simulate` 改为 `simulate-single`。只在南北各布 25 枚，东西两翼依旧按原规则走动。播放器提供南方、北方和研究全明视角。

四人双明使用 `-Mode four-dual`，己方与对家的身份在行动时可见。四人全明使用 `-Mode four-full`，行动时可见全盘。任何已有棋谱中的研究全明只切换显示。点击“落子前的棋手视角”会恢复该局实际给棋手的观察。

添加 `-ArchiveFlagReveal` 会按 Teaonly 的旧 QQ 棋谱启用司令阵亡亮旗。生成记录会保存所用规则与观察配置，方便复验。判和与退出继续用当前实验裁判。

四人模式可用 `powershell -NoProfile -File .\start-mvp.ps1 -ArchiveQQ` 试用 QQ 档案规则。它启用司令阵亡亮旗、档案坐标下的走棋方向、连续 71 手静步判和，以及先检查本手走子方和被碰方是否无着。当前 QQ 房规则及档案例外仍待核实。

## 夺旗练习

四暗练习默认使用本机构建中的 `v3-native-proof`（原生 v3＋可证胜）。练习包的 `config/dp-practice.json` 将证明限制为深度 5、25 万节点，时间上限关闭。缺少证明策略时依次回落到 `v3-native`、有本机 C3 布阵先验时的 `flag-route-belief`、`flag-route`。可用 `-Policy v3-native` 或 `-Policy flag-route-belief` 显式选择。公开导出包从两个内置策略中选择。练习局沿用自训的退场方式，并启用司令阵亡亮旗。两种原生 v3 回放均显示结果与走法。占位、行营保护和碰撞由裁判结算。

在源码仓库根目录运行 `build\junqi.exe ladder --level 1 --generate 100` 生成顺时针练习题，第二关用 `--level 2`。历史对照可用 `--rules config/ruleset.json`（第一关）或 `--rules config/ruleset-selfplay.json`（第二关）。用 `--position` 校验自定义局面时，由文件的 `rules` 字段指定规则档。

源码仓库的 `python tools/arena_runner.py 42` 默认用顺时针自训档，历史对照可加 `--rules config/ruleset-selfplay.json`。

第六排的第二、第四格是大本营，其中一格放军旗。其余三格是普通兵站。沿画出的公路线一步进营，也可以从底排相邻普通格进营。两个大本营都锁子。夺旗或耗尽敌席可动子会使该席出局。四国须让两敌席出局，单挑只须让对手出局。临时堵住时由裁判顺延。练习局无投降和主动跳过，也无真实时间倒数。

## 已验证与边界
版本：junqi-mvp-1；拓扑：experimental-129-v1。规则与观察配置校验并记录哈希。同版本、配置和种子可复现。
胜负/和棋与模拟截断分开；随机棋手仅用于运行验证。发布包无需Python/Node、无CDN、无外部模型图片、无服务端或QQ连接；Windows和系统浏览器为运行前提。
核心日志重放严格拒绝缺失尾部、非法走法、事件/快照/配置/拓扑不匹配。页面只验证格式序号，不取代核心规则校验。
开发校验：现有MSVC和Python/Node可用时，`powershell -NoProfile -File D:\junqi-lab\tools\check.ps1`。
JSON支持本工具schema的整数及直接UTF-8，暂不支持浮点/Unicode转义；不声称通用格式兼容。

## 研究能力与产品边界
已有单席回报驱动学习、模型保存和续训、冻结对照、公开历史证据及真人棋谱诊断；入口主要在 sim/ 和 tools/。夺旗练习只加载上述棋手及其适用的配置。尚未证明稳定逐代变强或真实房间效果。
Windows agent-autoloop 已支持一张声明票内的阶段自动接续。跨票的假设选择、开票和新触发仍由主控完成，见 [调度说明](ops/README.md)。不要重跑旧草稿或已完成计划。
规则变动需新版本和回归，不能把不同规则成绩直接比较。研究日志包含真值；策略训练输入仍须重建为当时可见信息，不因可复盘全明而获得读取底牌的权限。

## 实验启发式
发布目录运行 `powershell -NoProfile -File .\start-mvp.ps1 -Seed 42 -Policy heuristic-ns`。仍可显式选 `random`、`heuristic-ns`（南北）、`heuristic-ew`（东西）、`heuristic-all`、`heuristic-south` 或 `heuristic-east` 使用原来的对照配置。

碰撞感知启发式可用 `-Policy heuristic-2-all`，也支持 `heuristic-2-ns`、`heuristic-2-ew`、`heuristic-2-south` 和 `heuristic-2-east`。它按所选规则结算已经可见的接触，旧版启发式仍可用于历史回放和配对比较。

全盘身份已知时，可以用 `-Mode four-full -Policy heuristic-3-all` 对照当手团队终局优先。任一在场身份未知时，3 版沿用 2 版的可见信息判断。出战席后缀同上。
启发式只使用当前Observation，暂无历史记忆或概率推断。回放显示所选走法的分量评分，可跳至行动前的棋手视角；不是完整候选排名。
早期启发式的冻结 160 局实验中，双启发式 64 局全和，混合队伍增益区间跨零。详见 `docs/REPORTS/R4-summary.json`。训练与近期诊断结论见 [接手指南](docs/PROJECT_GUIDE.md)。

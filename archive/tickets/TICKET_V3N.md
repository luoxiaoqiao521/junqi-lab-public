# 票 V3N `v3n-native-port`：冻结 v3 的原生移植作新底座（票书格式 2）

用户 2026-12-11 裁定：底座从 T1 换成冻结 v3 的原生移植，移植保持私有、不进 GitHub；移植与 Python v3 逐着一致后，练习台缺省棋手切换为它（T1 保留为可选）。方案经 Gemini 商议（`docs/decisions.md` 同日条）。冻结的 Python v3 继续作强度尺子，不改不调（C12）。

## 依据

- T1 远弱于 v3「最好棋手对冻结 v3 队分 37%／34%（v3 同水平 50%）」：`docs/decisions.md:412`；Python v3 很慢「Python 仲裁对 v3 0.33 局/秒」：`docs/decisions.md:415`。
- 发布不得有外部运行依赖「发布零外部运行依赖」：`ops/HANDOFF.md:10`，所以 Python v3 不能进练习包。
- 配对工具已用关钟模式运行 v3「src['run'](sys.stdin,sys.stdout,use_clock=False)」：`tools/serial_public_teacher_replies.py:20`。
- 原生打印 v3 的事实（行数、指纹、只用标准库、无随机数；含 `time` 导入，开钟时按预算截断搜索）：`build/v3n/v3-facts.txt`。
- 冻结 v3 在顺时针下正常对局「冻结 v3 8/8、433 次决策无同步降级」：`archive/reports/cw-clockwise-profile.md:6`。
- 工程检查按正则扫描 `#include`、不求值预处理条件，产品目录单文件上限 500 行「if len(lines)>500:errors.append(f'{f}: exceeds 500 lines')」：`tools/check_engineering.py:10`；扫描的目录「for folder in ['core','observe','belief','strategy','sim','web','tools']:」：`tools/check_engineering.py:5`。
- 复杂度只计产品目录「PRODUCT = ('core', 'observe', 'belief', 'strategy', 'sim')」：`tools/complexity.py:11`。
- 导出发布按排除清单「BOOK_EXCLUSIONS = {」：`tools/publish_export.py:17`；发布检查的禁止路径「r'^(data|build|dist|third_party|QIPAN|junq|Layout library|新建文件夹|四国军棋电子书教程|四暗系统教程)/'」：`tools/publish_check.py:20`。
- 练习启动器的缺省棋手「{$Policy='flag-route-belief'}」：`start-mvp.ps1:9`。
- 原生打印 缺省棋手的全库调用方搜索（命令与结果）：`build/v3n/caller-search.txt`。练习启动器、网页（`web/app.js`）、回放（`sim/replay.h`）、启动器检查（`tests/cw2/check_launcher.py`）与说明文件引用缺省棋手名；其余是按名显式调用的测试与历史数据，不随缺省改变。

## 待测

- v3 中依赖迭代顺序的地方（字典、集合、并列取最先）与浮点运算顺序：第 1 段对照移植时逐处记录；逐着比对出现不一致时逐例查因。
- 关钟模式下 v3 单步最长耗时是否超出配对工具等待上限：第 2 段测，超过则报告。
- 移植后的速度、可执行文件大小（上限 5 MB）与练习包大小：第 3 段测。

## 设计选择

- **私有放置**：移植放在仓库顶层 `private/v3_native/`（本仓提交，本仓从不推送）。公开代码只加一个链接接口 `sim/private_player.h` 与一个返回"不存在"的公开桩 `sim/private_player_stub.cpp`；构建在 `private/` 存在时链接移植，否则链接桩。不用条件 `#include`（工程检查不求值预处理条件）。
- **发布隔离**：`tools/publish_export.py` 在导出时先剔除 `private/`；导出仓库的发布检查把 `private/` 列为禁止路径，本仓自查不因 `private/` 失败（加显式开关）；`tests/pub` 加回归用例。导出版缺省棋手自动回落为 T1。
- **逐着一致**：参照为关钟模式的 Python v3（只加包装，不改原文件）。顺时针两档各 100 局、四席全为 v3 与移植各一套，每个决策逐着一致；另做逐手强制回放（每手用参照的历史喂给移植，再比这一手），避免一处早期不一致掩盖后面的问题。要求 0 例无解释不一致；只允许经逐例证明是库函数末位舍入造成、且候选与信念完全相同、分差小于 1e-12、总数不超过 0.05% 的例外。
- **今后尺子统一关钟运行**，开钟与关钟结果不拼接。
- **切换**：逐着一致与下面各门都通过后，练习台缺省棋手改为移植（用户已批准）；`-Policy flag-route-belief` 保留可用。
- 一比一翻译，先求一致再求快；一致之前不做任何优化或改动。

## 主控裁定（2026-12-11，第 0 步问题卡后，经 Gemini 商议）

1. 晋升审计文件：`docs/REPORTS/v3n-promotion-audit.md`（主控已提交）。
2. 缺省回落：启动器向 `junqi.exe` 查询是否具备移植策略（能力查询，不看目录），依次选移植 → T1（本机有 C3 先验时）→ `flag-route`（不需先验）；`tests/cw2/check_launcher.py` 覆盖三种情况。
3. 状态化会话：新增公开接口 `sim/private_session.h`。严格按协议 v1：初始化只有席位、规则、行动顺序与预算，**不传本席开局**（协议 v1 不发送，`tools/arena_runner.py:136-143`）；每手只传本席 `Observation` 与连续的公开事件，从不传 `State`。`simulate` 为每席各建一个会话，不共享。移植策略 `records_decision()` 为假：回放与复盘不重跑 v3、不伪造 T1 的评分分项；网页按"无分项"显示。归档分支入口（`sim/branch.h`）保持 T1，不改。
4. 预算与协议：与全部尺子面板一致——协议 v1、`budget_ms=1000`、关钟（`tests/c2_paired_evidence.py:54`、`tests/rt/paired.py:84`、`tools/serial_public_teacher_replies.py:20`）；`simulate` 中移植的预算固定为 1000。逐着一致的 200 局种子与封存表（C13）及各面板不重合。先做小探针：两档各 4 局、四席全为 v3，测最长单步耗时，等待上限 60 秒。
5. 陷阱：移植是冻结尺子的拷贝，验收为逐着一致＋整局 16/16 隔离＋`private/` 只读接口输入的静态检查。HB 陷阱对移植作非阻塞诊断（若 Python v3 能接受该稀疏局面就记录其选择，否则记"不适用"）；此后在移植之上的每个改动都以陷阱为阻塞门。

## 约束

须守 C12（Python v3 冻结，不改不调）、C15、C20（移植只读本席观察，不读真值）。私有源码与私有二进制不入 GitHub 与公开导出；本机练习包 `dist/`（从不推送、发布检查已禁止）可以带链接了移植的可执行文件；人谱不进入本票。C01、C04、C05、C06、C07、C08、C11、C14 约束 `sim/decision.h` 的评分项与搜索：本票在该文件只经公开接口登记一个策略名，不改任何现有评分或搜索；移植本身是 v3 的一比一翻译，不新增评分项。

## 做什么

1. 第 1 段 移植：一比一把 v3 译成 C++ 放入 `private/v3_native/`，按 v3 的结构分文件；公开接口与桩；构建开关。
2. 第 2 段 一致：逐着对局比对（顺时针两档各 100 局）与逐手强制回放；不一致逐例查因修正，直至满足设计选择中的标准。
3. 第 3 段 隔离与工程：私有目录的静态检查（禁止包含读真值的头文件，如 `core/state.h` 中的完整局面写入口与 `observe/filter.h` 以外的真值来源，以实际依赖为准）；顺时针两档隔离 16/16；融合与搭档互知陷阱接入；速度、可执行文件与练习包大小。
4. 第 4 段 发布隔离：导出剔除、导出仓库禁止路径、本仓自查开关、`tests/pub` 回归；导出版构建与检查通过（用临时导出目录验证，不推送）。
5. 第 5 段 切换：练习启动器缺省改为移植，网页、回放、启动器检查与说明同步；导出版缺省回落 T1。

## 验收（预登记）
1. 逐着一致满足设计选择中的标准（两档各 100 局全部决策，加逐手强制回放）。
2. 隔离 16/16（两档），两陷阱通过，私有目录静态检查通过。
3. 可执行文件不超过 5 MB，练习包不超过 40 MB 目标、100 MB 硬限；报告每着耗时 p50/p95/最大与每秒局数。
4. 临时导出目录中不含 `private/`，导出版构建与工程检查通过，缺省为 T1。
5. 本仓练习启动缺省为移植，显式 `-Policy flag-route-belief` 可用；黄金日志、C1 审计逐字节不变；带票 Fast 与全量检查退出 0。未通过须写复盘。

## 结构变化
- 关键席：移植按 v3 原样处理行动次序与搭档代理（v3 从开局包读行动顺序）；逐着比对覆盖四席。
- 淘汰席、碰撞／吃子／亮旗：两档各 100 局自然覆盖；回执报告各类事件数。
- 缓存冷／热：v3 若有跨步缓存，移植同样实现；冷热各跑一次，逐着一致。

## 门的盲区
- 逐着一致：抓住翻译错误；抓不住 v3 本身的弱点（那是下一步改进的对象）。
- 发布隔离：抓住导出时私有代码泄漏；抓不住手工复制到公开仓库（由发布流程约束）。

## 范围
`private/v3_native`、`sim/private_player.h`、`sim/private_player_stub.cpp`、`sim/decision.h`（只经公开接口登记策略名）、`tools/fast_check.py`、`tools/build_targets`、`tools/publish_export.py`、`tools/publish_check.py`、`tools/check_engineering.py`、`tests/pub`、`tests/v3n`、`tests/cw2/check_launcher.py`、`start-mvp.ps1`、`README.md`、`web/app.js`、`sim/replay.h`、`tests/verify/v3n-native-port.py`、`docs/TICKET_V3N.md`、`docs/REPORTS/v3n-native-port.md`、`ops/tasks/v3n-native-port.json`。
重算经 `python tools/cpu_lock.py -- <命令>`；RT2、EG 占锁时排队。冻结 v3 与先验用 `tools/worktree_assets.py` 配发并核对 C12 指纹。

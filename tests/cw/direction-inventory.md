# CW 第 0 步与第 1 段静态证据

基线 `7b71170`。在基线源码中扫描 `core/`、`observe/`、`belief/`、`strategy/`、`sim/`、`tests/`、`tools/`、`experiments/`、`web/` 的规则档引用、方向字段、席号取模、几何变换和显示入口。另从发布启动器追到练习规则档与打包白名单。

## 第 0 步依据核对

| 票书依据 | 结论核对 |
| --- | --- |
| 默认档逆时针、R1 待定 | `config/ruleset.json:11` 是运行值，`config/ruleset.json:30` 是证据备注。 |
| 自对弈档逆时针 | `config/ruleset-selfplay.json:25` 与 `config/ruleset-selfplay-reveal.json:25` 均显式给定 `ccw`。三个检入档均为逆时针。发布启动器另有 `-ArchiveQQ`，它派生一个顺时针档并可运行模拟（`start-mvp.ps1:57-79`），所以三个文件的取值不能代表所有运行路径。 |
| 引擎支持双向 | `core/rules.cpp:73` 把 `cw` 解析为 `ccw=false`；`core/rules.h:26-28` 在四席中分别加 1 与减 1；`core/state.cpp:93-109` 按相同函数查找可行动席。 |
| 编号约定 | `core/board.h:2-4` 与 `core/board.cpp:9-15` 一致，南／东／北／西的席号是几何顺序。 |
| 对家同队 | `core/types.h:25` 取席号奇偶，四席中相差 2 的席同队。 |
| v3 协议传方向 | `sim/arena_protocol.h:34-41` 从规则生成四席顺序；`tools/arena_runner.py:128-145` 把公共 init 字段转发各席。该路径证明字段可达，v3 的同步与走子仍需冒烟。 |
| V0 训练方向与 C17 | `docs/decisions.md:665` 对应 FD 回执的合计结论，`ops/constraints.json:194` 规定镜像规范化或加方向重训前禁止价值用途。本轮未复查原始训练数据。 |

## 第 1 段清点

类别 A 读取规则、随输入取方向或委托裁判，B 固定方向或固定读入逆时针配置，C 几何、样本或旧结果的方位约定。

| 锚点 | 类别 | 消费者 | 处置 |
| --- | --- | --- | --- |
| `core/rules.cpp:73,114`、`core/rules.h:11,26-28`、`core/state.cpp:93-109`、`sim/main.cpp:43-64` | A | 解析、指纹、先手及跳过退场席 | 保留。实验方向按显式规则，C++ 默认构造的逆时针值由解析覆盖。 |
| `observe/observation.h:5-19`、`belief/collision.h:61`、`belief/capture_ledger.h:330-332` | A | 观察记录当前席，碰撞推演按规则遍历，账本只比较碰撞规则 | 保留。观察对象无方向字段，调用者提供对局规则。 |
| `sim/public_flag_reply.h:96`、`sim/replay_deadline.h:19`、`sim/flag_interception.h:22,58`、`sim/flag_guard_transfer.h:29`、`sim/flag_urgency.h:13`、`sim/exchange_counterplay.h:17-18` | A | 回应窗口、旗威胁和交换诊断 | `next_seat` 或按 `rules.ccw` 选正反偏移。 |
| `sim/formation_pair.h:50`、`sim/goal_followthrough.h:67`、`sim/opening_train.h:30-31`、`sim/parent_update_audit.h:84`、`sim/partner_divergence.h:23,110-111`、`sim/transfer_probe.h:76` | A | 布阵、教学、对家与对手归因 | 直接读 `rules.ccw`，现有代码支持两方向。 |
| `sim/arena_protocol.h:34-41,139-143`、`tools/arena_runner.py:128-167,191-206` | A | 裁判通信、按 actor 分发、可覆写的 Python arena 入口 | 保留。私有参数 `_rules` 可用于票内冒烟，实际玩家处理仍需实测。 |
| `sim/replay.h:15-50,76-77`、`sim/archive_review.h:88-117,163-175,251-268`、`sim/branch.h:149-169` | A | 普通回放读头部规则、导入尝试两方向、档案控制事件携带席位 | 保留。归档所用规则模板会覆盖方向，按原规则回放。 |
| `strategy/public_policy_value.h:82,138-153`、`sim/public_policy_value_input.h:45` | A／C | 公共模型输入 | 有方向 one-hot，地理相对席与棋盘坐标仍需映射。既有权重的可迁移性另测。 |
| `web/app.js:39-57,133-140,214-226,267-269`、`web/review.js:129-133`、`web/demo.js:1` | A／C | 网页回放和历史演示 | 行动席取已记录的 `frame.turn`，上一手／下一手走时间轴。演示带历史逆时针规则，作为旧日志保留。 |
| `sim/ladder.h:54-57,101-103,237-257` | A／B | 练习梯造局及 CLI | 造局按 `next_seat` 选对手，`--position` 可提供规则档。两级生成模式内置旧路径，使 `--generate` 的默认方向仍为逆时针，迁移须另票。 |
| `start-mvp.ps1:8-10,45-66,76-79` | B | 本机与发行包的默认练习、非练习模拟及档案模拟 | 默认策略走练习路径，读取旧逆时针自对弈档，只覆写亮旗。其他默认模拟读旧逆时针默认档。归档模拟单独固定为顺时针，该兼容用途保留。 |
| `tools/package.ps1:6`、`tools/check_engineering.py:27-29` | B | 发行包配置清单与验证 | 两份旧档是包内仅有的行棋档；发布启动器迁移需同步准入 CW 档。 |
| `tools/arena_runner.py:16,191-193,247-256`、`tools/wave4_arena_runtime.py:15,44` | B | Arena CLI 默认档与 Wave 4 固定协议配置 | CLI 无规则档参数，默认顺时针需要改入口。Wave 4 配置用于已登记协议验证，顺时针实验可显式传档。 |
| `tools/learn_short.py:17`、`tools/calibrate_selfplay_evaluation_signal.py:24`、`tools/serial_m1_combination.py:17`、`tools/serial_public_policy_generation.py`、`tools/serial_public_teacher_replies.py`、`tools/serial_public_value_calibration.py`、`tools/serial_public_full_continuation.py`、`tools/serial_wave1_policy.py`、`tools/serial_grandmaster_v4.py` | B | 实验和训练复跑默认/快照 | 读旧规则或检查旧指纹。需用于新实验时逐入口指定 CW、分离快照与指纹；已冻结运行按旧档复算。 |
| `tools/evaluate.py:6-14`、`tools/integration.py:12-16,153-164`、`tools/check.ps1:64-67`、`tools/frozen_gates.py:13,32,81-83`、`tests/inv/verify.py:36-37` | B | R4、黄金日志、C1、旧回归门 | 固定口径。保留逆时针形参、黄金件和验证输出。 |
| `tools/compare_qq_rules.py:27-49`、`tools/audit_qq_archive.py:94,122-124`、`tools/verify_archive_cycle_exit_options.py:159` | A／B／C | 顺序统计与档案专用检查 | 对比工具从事件推断方向，另有固定地理枚举。两个审计入口按原谱坐标写死顺时针前序或后序；泛化到任意方向需传规则，保留历史审计。 |
| `tests/inv/referee.h:50,115,207`、`tests/s0_tactical_search.cpp:133-141`、`tests/fd/feature_coverage.cpp:13-28`、`tests/arena_input_parity.cpp:66`、`tests/web_logic.cjs:193` | A／B | 裁判不变量、搜索反例、FD 特征、协议与网页夹具 | 分别覆盖双向、读规则或显式拟合档案。保留其构造条件。 |
| `tests/bottom_and_rail_cases.h:16,71,96,139`、`tests/s0_tactical_search.cpp:83,172-173`、`tests/full_information_fixtures.h:199`、`tests/p0_3_conversion.cpp:116,131,203`、`tests/p0_3b_certified_win.cpp:31`、`tests/inv/hb_fusion.cpp:156`、`tests/r2/repetition.cpp:115` | B／C | 固定席测试、静态邻边或逆时针战术构造 | 几何断言原样保留。需要特定响应窗的固定夹具在 CW 下另给镜像输入和期望值。 |
| `tests/deadline_*.h`、`tests/replay_*`、`tests/hypothesis_archive.cpp:316-347`、`tests/j1_judgment.cpp:140-143`、`tests/j2/replay.h:76-79`、`tests/f1a/positions.cpp:118-122`、`tests/fd/coverage.py:70-83` | A／B／C | 档案复算、合成战术和旧判断实验 | 档案传入方向，单向合成臂保留固定构造。C20 限制旧真值标签重用。 |
| `core/board.h:2-4`、`core/board.cpp:9-15,111-120`、`core/types.h:25`、`sim/credit_window.h:13`、`sim/exchange_counterexamples.h:29-30`、`sim/flag_guard_transfer.h:11-12` | C | 棋盘及双方枚举 | `s+1` 用作物理方位或和 `s+3` 一并枚举，`s+2` 是对家。保留几何，只映射节点和席号。 |
| `tools/c3_layout_data.py:62-75,145-148`、`tools/c3_human_layout_prior.py:97-121,208`、`belief/opening_prior.h:16-26`、`belief/seat_posterior.h:33-35,251`、`sim/opening_prior_file.h:25-32` | C | C3 切分和先验消费者 | 镜像用于分族防泄漏，统计保留席内左右列，使用时按同一局部槽位取样。镜像比较将 `c` 映为 `4-c` 后再比较概率及布局，保持原先验文件只读。 |
| `tools/archive_pressure_training.py:56-76,280`、`sim/f1_symmetry.h:6-23`、`experiments/f1/samples.py`、`experiments/f1/train.py` | C | 归档训练坐标、F1 样本与 V0 | 档案训练存在既有反射，避免再反一次。F1 旋转保持手性，V0 方向来源见 FD，价值使用继续受 C17 约束。 |

## 第 2 段镜像及复跑

映射 `(gr,gc) ↦ (gr,16-gc)`、`s ↦ (-s) mod 4`、席内 `(r,c) ↦ (r,4-c)`。棋子 ID 由所属席和部署槽位组成，两项分别按席和部署点映射。首手、行动者、座位相关掩码、逐席出局原因和走子端点走同一映射。队伍奇偶、军衔、步数、静步计数、碰撞结果和终局原因保持原值。规则批次按各档独立运行，使用相同的 200 组种子 `616001–616200`。从 CCW 裁判的合法着里选定一着，CW 裁判必须有完整对应合法集并能执行其镜像着，然后对齐两边状态与事件；包括跳过已退场席、暂时无着跳过、亮旗、夺旗清场及终局。夹具先检查公路、铁路邻接和整条直通线路。

| 档 | 等价局 | 手数 | 碰撞手 | 淘汰手 | 亮旗手 | 暂无着顺延手 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 默认实验 | 200/200 | 133,765 | 11,767 | 355 | 0 | 0 |
| 自对弈 | 200/200 | 142,113 | 12,056 | 252 | 0 | 10,590 |
| 自对弈亮旗 | 200/200 | 142,113 | 12,056 | 252 | 452 | 10,590 |

两个方向的规则和状态原始指纹不同。逐手比较先映射有坐标或席位含义的字段，按各档生成对应结果再比较。T1 和 HB 将原夹具的固定席位、节点与输入暗子布局镜像，保留原检查及注入真值的对照。RT 从本机 RT 工作树 `199b574` 的隔离入口编译，原工作树的可执行文件和配置保持原状。练习梯用相同生成器和种子，显式传入两级的 CW 档。冻结 v3 每档四席各试一局，用 C13 开发布局种子 `915601–915608`，100 ms 原生决策预算，三席固定 `flag-route`。保留冻结 v3 的入口，由测试观察其同步状态、合法着与退出码。

C3 聚合计数以部署槽下标读取。25 槽中 10 对互换，20 槽的反射边际分布改变，经验分布最大总变差为 0.103977。历史 CCW 局镜像时须同样镜像其输入先验，才能得到对应的条件分布。新 CW 实验直接使用顺时针来源的 C3，仍需单独测其策略收益。

## 第 3 段历史结果的适用范围

| 历史材料 | 可换算或复用 | 原口径限定 |
| --- | --- | --- |
| 迭代与晋升面板 | 在相同规则变体下，已保存的裁判轨迹、角色席位与固定场景可经映射重演，保持原队伍结果和事件类型 | 面板策略实选、队分、晋升判断只按各自冻结的 CCW 面板解释。CW 重新评估才有新面板分数。晋升清单保持封存。 |
| T0 功效校准 | 可复用配对布局族、块方差和截断区间的估计做法 | 79／309 块的规划取值来自 CCW 的实测方差和截断。CW 功效须用 CW 数据校准。 |
| CA 常数消融 | 可映射根、候选着和公开证据，用作 CW 的复核题 | 改着数、收益和常数排序属于原固定根、档与棋手版本，CW 的实际选择须复测。 |
| RT 第一段 | 可复用对照设计、门槛和按世界聚合口径。本票的 CW 隔离仅验证输入边界 | 第一段分数、回落比例和中期界限只对原 CCW 运行成立。CW 单独重跑后再判断。 |
| V0 与 C17 | 裁判映射可支撑以后验证 V0 的方向规范化 | 本票夹具未连接 V0 特征或价值入口，C17 仍生效。 |

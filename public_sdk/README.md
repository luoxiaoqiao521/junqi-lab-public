# 四国军棋四暗参赛接口

协议 v1 使用 UTF-8 JSONL。一条消息一行，发送后立即刷新。单条消息上限 262144 字节（含换行）。进程持有一个席位，从 `init` 读到 `match_end` 后正常退出。运行 `python check.py` 可验证模板的基本收发。

| 消息 | 方向 | 内容 |
| --- | --- | --- |
| `init` | 裁判到棋手 | `version`、`episode`、`seat`、`match_kind`、`observation`、`budget_ms`、`first_actor`、`turn_order`、`rules`、`nodes`、`roads`、`rails` |
| `turn` | 裁判到当值棋手 | `version`、`episode`、`actor`、`ply`、`quiet`、`visible_flags`、`seats`、`ranks`、`legal`、`events` |
| `act` | 棋手到裁判 | 原样回写 `version`、`episode`、`actor`、`ply`，用 `move:[from,to]` 选择本次合法着 |
| `match_end` | 裁判到还在运行的棋手 | `version`、`episode`、`seat`、`ply`、`kind`、`winner`、`reason`、`events` |

每条消息均另有 `type` 字段。棋手只在收到 `turn` 后回复一条 `act`。首个 `turn` 可能已落子多次。对每个席位，`events` 从上次收到的事件编号之后开始，延续到本次 `ply`。`match_end` 给仍在运行的棋手补发尾部事件。事件用数组编码 `[ply,actor,from,to,collision,reveal,retired,skipped]`。第一个实走事件编号为 1。自动跳过及出局用掩码表示。

`nodes` 用下标标识点位，每项为 `[列,行,节点类型]`。道路、铁路分别给无向边的两个点位下标。点位、规则和合法着均由裁判生成。 `seats` 使用 −1 表示空位，0–3 表示席号。 `ranks` 使用 −1 表示空位或身份未知，0–11 依次为军旗、地雷、炸弹、工兵、排长、连长、营长、团长、旅长、师长、军长、司令。 `collision` 的 0–3 依次为移动、攻赢、守赢、双亡。 `reveal`、`retired`、`skipped` 和 `visible_flags` 的第 s 位对应席 s。

队伍 0 是席 0 和 2，队伍 1 是席 1 和 3。`kind` 为 `natural`、`technical` 或 `truncated`。`winner` 可为 0、1 或空。当前本地开发版把确证的非法回复、棋手崩溃及超时记为该队技术负。裁判设施故障中止验收，技术负和截断不产自然训练标签。

协议和语言独立。仓库内的 C++17 适配器和 Python 3 模板都有本机测试。这里的进程边界用于可信开发，陌生选手的执行须另有经过验证的文件、网络和身份隔离。

## 按席选择协议 v2

运行器默认四席协议 v1。可信本地开发可用 `python tools/arena_runner.py 8147 --seat-protocols 1 2 2 1` 给东、北两席启用 v2。仅给声明 v2 的进程在 `init` 增发 `own_opening`，其中 25 个 `[点号,军衔]` 按点号升序排列，为接收席零手时的初阵。消费首个 `turn.events` 之前按这份快照初始化实体，可追踪首手前已阵亡的己子。v2 席的四类消息均使用 `version:2`。同桌 v1 席继续收到原协议。每席须按收到的版本回填 `act`。

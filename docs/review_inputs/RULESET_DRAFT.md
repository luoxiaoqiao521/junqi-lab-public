# 规则配置草案（供 P0-02 使用）

所有来源均不是 QQ 官方说明。"多源一致"只表示各平台写法一致，仍须对照 QQ 实际房间。
状态：多源一致（非QQ）/ 单源 / 分歧 / 待确认。待确认项必须有"实验取值"，并在回执中列出，不得标成"已确认"。

来源缩写：
- M 萌娘百科 https://zh.moegirl.org.cn/%E9%99%86%E6%88%98%E6%A3%8B
- J JJ 规则页 https://www.jj.cn/news/13/20100421192200002894.shtml
- Y 远航规则 https://www.yhgame.cn/rules/game-fourensign.html
- H 汉程体育 https://ty.httpcn.com/baike/qipai_siguojunqi.shtml
- G1 边锋规则 https://wap.gameabc.com/project/201910/249.html
- G2 https://www.gameabc.com/news/201704/3334.html
- G3 https://www.gameabc.com/news/201704/3388.html
- GD 游戏狗 https://www.gamedog.cn/games/a/2625240.html
- GK GwanKei core.cpp https://raw.githubusercontent.com/910JQK/GwanKei/master/core.cpp
- S siguo 实现 https://github.com/forknay/siguo

## 棋盘与棋子

| 配置键 | 实验取值 | 状态 | 来源 / 说明 |
|---|---|---|---|
| board.points | 129 | 多源一致 | M；GK 按其编码规则可推得 129（需独立复算） |
| board.per_seat | 30 点：5 行营、23 兵站、2 大本营 | 多源一致 | M |
| board.center | 九宫 9 点 | 多源一致 | M, GK |
| pieces.per_seat | 25：军旗/司令/军长各1；师长/旅长/团长/营长/炸弹各2；连长/排长/工兵/地雷各3 | 多源一致 | M, GD |
| team.allies | 对家为队友 | 多源一致 | M, GD |

## 布局

| 配置键 | 实验取值 | 状态 | 来源 / 说明 |
|---|---|---|---|
| layout.flag_in_hq | true | 多源一致 | J, G2 |
| layout.mine_last_two_rows | true | 多源一致 | J, G2 |
| layout.bomb_not_front_row | true | 多源一致 | J, G2 |
| layout.camps_empty_at_start | true | 由"25 子占 23 兵站 + 2 大本营"推得 | J |

## 行棋

| 配置键 | 实验取值 | 状态 | 来源 / 说明 |
|---|---|---|---|
| turn.order | 逆时针 | 多源一致 | M, G2；有应用提供顺/逆两种，QQ 待确认 |
| move.road | 公路每次 1 步 | 多源一致 | GD |
| move.rail | 工兵无阻挡时可任意行走（含转弯）；其他子只能直线或弧线，不转直角弯；被子阻挡则止 | 单源 | GD；"阻挡"细则待测试确认 |
| hq.immobile | 进入大本营的子不能再动；地雷不能动 | 单源 | J |
| camp.safe | 行营内的子不能被攻击 | 多源一致 | GD, G1 |

## 碰撞

| 配置键 | 实验取值 | 状态 | 来源 / 说明 |
|---|---|---|---|
| combat.rank_order | 司令>军长>师长>旅长>团长>营长>连长>排长>工兵 | 多源一致 | 多处 |
| combat.equal | 同归于尽 | 多源一致 | 多处 |
| combat.bomb_vs_unit | 同归于尽 | 多源一致 | 多处 |
| combat.engineer_vs_mine | 工兵胜 | 多源一致 | 多处 |
| combat.other_vs_mine | 攻击方败 | 单源 | G1 |
| combat.bomb_vs_mine | 同归于尽 | 待确认 | 仅 GK 实现如此 |
| combat.bomb_vs_flag | 分歧：同归于尽(GK) / 炸弹可炸军旗(G1) | 分歧 | 两个取值都要做用例 |
| combat.flag_capture | 军旗被扛，该方出局 | 多源一致 | H, G1 |

## 淘汰与终局

| 配置键 | 实验取值 | 状态 | 来源 / 说明 |
|---|---|---|---|
| elim.no_legal_move | 出局 | 多源一致 | H, G2 |
| elim.both_stuck | 轮到走棋的一方判负 | 单源 | H |
| elim.piece_handling | 未知 | 待确认 | 出局方棋子是否保留、是否可被队友操控 |
| elim.last_two_mutual | 攻击方胜 | 单源 | G3 |
| marshal_death.reveal_flag | false | 待确认 | S 将其作为规范规则，QQ 未证实 |
| surrender.min_ply | 20 | 单源 | G1；投降后队友继续 |
| draw.agreement | 各方同意 | 多源一致 | H, G1 |
| timeout | 5 次判负 | 单源 | G3；离线引擎不使用，仅保留事件类型 |

## 判和与步数

| 配置键 | 实验取值 | 状态 | 来源 / 说明 |
|---|---|---|---|
| draw.no_progress.limit | 70 | 多源一致（非QQ） | J, Y, H |
| draw.no_progress.reset_on | collision | 分歧 | J 写"碰撞"，Y 写"吃子"，H 写"损子"；同归于尽算不算，待测 |
| draw.no_progress.unit | ply（一次落子） | 待确认 | 来源未说明按落子还是按整轮 |
| draw.total_ply_cap | 关闭 | 待确认 | H 称网络平台有限定，未给数字 |
| sim.truncation_cap | 单独配置 | — | 仅为防止模拟无限运行；到达时标 TRUNCATED，不算和棋 |

## 观察与揭示（影响推断，优先级最高）

| 配置键 | 实验取值 | 状态 | 来源 / 说明 |
|---|---|---|---|
| observation.own_pieces_visible | true | 已知 | — |
| observation.ally_visibility | none | 用户确认（四暗），待与 QQ 房间核对 | 若改为双明，只需改此项 |
| reveal.on_collision | result_only | 待确认 | 备选：dead_piece_rank_public / both_public。决定"谁能看到碰撞后哪些身份" |
| reveal.on_game_end | 未知 | 待确认 | 对局结束后是否揭晓全部暗子，决定真实复盘能否取得身份标签 |

## P0-02 验收

- 每个配置键都有：实验取值、状态、来源、备选取值列表。
- 状态为"分歧"或"待确认"的键，各有至少两个取值的测试用例（见 RULE_TESTS.md）。
- 不得在任何文件中把"多源一致（非QQ）"写成"QQ 已确认"。

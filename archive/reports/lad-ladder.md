结论 通过，codex/lad-ladder 完成 LAD 本票验收。
做了什么 在练习台所用的 junqi.exe 接入 ladder，复用原棋手选着，以原始规则的单次裁判 step 枚举胜着，失败时保存逐子删减的反例。删除无。
门槛 1 通过。种子 20261208 生成 10,000 个唯一局面，五类各 2,000。每类每个行动席每种可动军衔各 50 个锚定着。军旗和地雷不能走，作起点各 0，作局面棋子均有覆盖。
门槛 2 通过。flag-route、flag-route-evidence、flag-route-belief（冻结先验）和 heuristic-3 同批各 6,000/6,000。夺旗继续组各 2,000 个，裁判胜着均为空，三种旗路各选择夺旗 1,933 次，heuristic-3 选择 1,861 次。
门槛 3 通过。2,000 个 L1-delayed 局面当手胜着均为空，已原样保留。自摆胜局与非法输入通过，随机棋手的反例由 9 子缩到 4 子，重放仍失败，逐个检查任一单子删除。
门槛 4 通过。黄金日志和 C1 四策略 240 局审计逐字节一致，全量 check 带票退出 0，耗时 368.034 秒。
产物 `tests/lad/verify.py` 验收入口，`tests/lad/l1-delayed.jsonl` 第 3 关冻结样本，`build/lad-panel-yh1pcbql/coverage.json` 分席分军衔计数及四臂 JSONL，完整日志 `build/lad-check.log` 和 `build/lad-verify.log`。
产物 从仓库根目录运行 `build/junqi.exe ladder --position <文件>`。输入 JSON 含规则文件路径 `rules`、`turn` 和 `pieces`，棋子行用 `[点位, 席位, 军衔编号]`，空席推断为出局。时钟从零起算。
未确认 本轮未验第 2、3 关，QQ 兼容性仍 pending。
关键数 面板 SHA-256 f0c7e01ea2207ead18e2b6ee42ed4b4a78e786053669ca8a4058fed470b4d56e。冻结延后样本 SHA-256 c7e88808038301ac02cc1b31779c765b9bf6200c03fc0494ce5a428734b06f24。
关键数 验收用时 12.734 秒，四臂合计 40,000 次选着，含读写与验证约 3,141 次/秒，峰值内存未测。
待决问题 无。

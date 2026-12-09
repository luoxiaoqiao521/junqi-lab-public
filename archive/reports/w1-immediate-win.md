结论 `codex/w1-immediate-win` 实现与本票门槛通过。
做了什么 将裁判 `step` 证明通过的当手团队胜放在 `choose` 首位。逐一核验目标相容军衔，其他非本席暗子能动性须固定。评分常数无改动。本次删除无。
门槛 ① 配置和范围校验通过，scope、agent lint、复杂度 PASS。② 38 着全明例复现旧版漏选，W1 全明与四暗命中。目标可反胜、剩余敌子能动性不定、同时耗尽、旗雷对调皆拒绝，旗雷均致胜时接受。暗搭档三规则档阴阳例通过。③ J1 三策略各 6,710 根，按 `flag-route`、`flag-route-evidence`、`flag-route-belief` 顺序，可证胜根 0／9／22，漏选 0／0／1 → 0／0／0。④ 16 组不同暗盘同观察实选一致，阳性 16/16。⑤ 冻结 11/11，C1、C2、P0-3b 及 seed 42 黄金日志逐字节一致。⑥ 带票全量 check 退出 0。
产物 `build/w1-fixtures.log`、`build/w1/judgment.json`、`build/w1-frozen.log`、`build/w1-full-check.log`。
未确认 票书未给用户原残局坐标，以相同棋子、38 着、唯一胜着和 4／6 普通分值自行重建夹具。J1 实选共改 3 手，1 手补上漏胜，另 2 手的新旧选择均为可证胜着。时延只测 `choose`，同根同种子，基线先测。QQ 兼容性 pending。
关键数 J1 根集 SHA-256 `cc7e01e3c38b257f9effded554eb6d2a481c6ddf10a799eecadfac3e3c5c82f5`。三臂配对增量 P99 为 0.0012／0.0054／0.0471 ms，均低于 0.2 ms。C1 哈希前缀 `f45e039f`，seed 42 `cb9ae7c4`。全量 330.025 秒，内存峰值未测。
待决问题 无。

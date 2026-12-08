# 竞技场先验守卫

- 结论 主控亲做；`selfplay-arena` 对用先验的策略（含 `--candidate`）未给先验时拒绝启动，显式 `--prior none` 才允许无先验。
- 做了什么 `sim/selfplay_arena.h` 加守卫与 `--prior none`；`tests/verify/e0-arena.py` 中 T1 三处显式 `--prior none`（保持原比较口径），并加拒绝用例。
- 门槛 手测四例通过；E0 verify 退出 0（吞吐门槛仍为预登记 100 局/秒且未达，以显式豁免记录；不改写门槛）；全量 check 280.3 秒退出 0；lint、范围、棘轮通过。
- 产物 `build/arena-prior-guard/` 下 verify 与 check 日志。
- 未确认 带先验的竞技场吞吐（E0 的 13.6 局/秒测的是无先验棋手）。
- 关键数 起因：E0 未带先验测得 T1 自对弈 191/200 和，带先验同种子仅 6/200。
- 待决问题 无。

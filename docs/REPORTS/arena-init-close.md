# 初始化写入故障与无首手收盘

第 761、762 轮由 Windows 中台执行。初始化写入在席 0、1、3 发生 closed-pipe 的注入通过。失败前成功写入的棋手各收到一次收盘，失败席和尚未写入初始化的席位直接清理。技术负、责任席、无自然训练标签及无虚构走棋均与原裁判决定一致。正常一手截断仍有三席零次出着，四席均正常消费收盘。

整库检查通过，耗时 148.22 秒。修改仅涉及成功写入 init 的席位集合。该集合不代表棋手已经完成初始化。独立收盘限时、不读取管道、工作目录隔离和 ready 的收益另立对照。

[业务回执](../../build/serial/verify-arena-init-close-before-first-turn-68da176f71684bc91b11/0.json) · [整库回执](../../build/serial/verify-arena-init-close-before-first-turn-68da176f71684bc91b11/1.log)

结论 FAST 按主控修订通过本轮验收，分支 `codex/fast-check`，初测基线 `e071a97`。
做了什么 单次初始化 MSVC，四个 core 对象供各目标复用，目标与头探针各用 `/MP` 批编。删除逐目标初始化、重复编译 core 和逐头启动编译器的循环。
做了什么 在 `build/fast-check/` 按编译器、参数和 MSVC 实际传递依赖缓存。快检按测试输入触发，始终保留 C5 冻结样本及工程门禁，整次成功才更新测试通过记录。
门槛 冷缓存全量退出 0，30/30 源和 81/81 头探针重编。黄金 seed42 `cb9ae7c4…`、C1 四策略 240 局 `f45e039f…` 字节一致，hypothesis 两项输出一致。
门槛 发布包 12/12 路径和各项大小一致，共 2,508,288 字节。11 个文件 SHA-256 一致，重链接的 `junqi.exe` 大小仍为 1,011,200 字节，二进制 SHA-256 改变。
门槛 速度门全部通过。热全量 38.087 秒／8.64×，tests 10.542 秒／31.20×，Web 8.925 秒／36.85×，共享头 62.070 秒／5.30×。共享头重编 25/30 源和 35/81 头探针。
门槛 五个历史失败均被快检拦下。C0 缺票、B1 越界、E0 复杂度、K1 缺直接 include、公开策略价值溢出。另拦截 C1 场次负例，溢出 0 重编复跑仍失败。
产物 原基线 `build/fast-check-baseline.log` 与 `build/fast-check-baseline-timings.txt`，最终全量 `build/fast-check-final-cold.log` 与 `build/fast-check-final-equivalence.txt`，速度及复现 `build/fast-check-benchmarks.log`、`build/fast-check-historical.log`、`build/fast-check-evidence/`。
未确认 峰值内存未测。沿用全量检查所列浏览器目视、QQ 兼容性和独立拓扑未验证项。
关键数 原全量 328.937 秒，前三项头探针 150.165 秒、目标编译 123.935 秒、hypothesis 18.652 秒。最终冷全量 74.052 秒／4.44×，CPU 锁排队均不计入。
待决问题 无。

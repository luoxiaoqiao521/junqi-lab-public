结论 通过本票代码门槛，分支 `codex/tr-truncation-label`。实现由 Codex（经 agent-cast 派活）完成，主控修正一处缺陷并独立复验；旧 V0 标签逐字节比较未做。
做了什么 `experiments/f1/samples.py` 增 `labeled_rows`，F1b 读入、切分、训练与评估前排除实验截断并按来源报告排除行数；`tests/f1a/run.py` 注明 0.5 断言只验格式往返；新增 `tests/f1a/truncation_labels.py`。主控修正：排除行数原为 NumPy int64，写结果 JSON 时报错，改为 `int`。删除项无。
门槛 ① 用项目训练环境运行新回归：通过；临时撤掉三处过滤后失败（截断占位符进入标签），恢复后通过。② 带票 Fast 与全量检查结果见产物日志。③ 旧 V0 训练标签逐字节比较未验证（需冻结人谱衍生输入，本票不读）；依 F1a 历史回执两来源无截断，预期不变。
产物 上述代码与测试；全量检查日志 `build/merge-full.log`（以 `CHECK HEAD` 绑定提交）。
未确认 新回归依赖 PyTorch，未接入 `tools/check.ps1`，只在训练环境手动运行；旧 V0 标签比较未做。
关键数 合成夹具每来源 13 行，排除 4 行截断、保留 9 行（含真实和棋）。Codex 用时 4 分 54 秒；Codex 本机沙箱缺 NumPy、PyTorch，未能自测，缺陷由主控复验发现。
待决问题 无。

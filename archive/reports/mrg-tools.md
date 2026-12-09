结论 通过本轮工具及带票检查，分支 `codex/mrg-tools`。第 0 步发现原基线包含开工前的保护文件差异，主控裁定后由 `3c4b95e` 更正基线为 `83a2a36`。
做了什么 实现带 main 和工人状态门槛的合并工具、可重试的复杂度接受、忽略目录复制和清理。CPU 锁追加持锁 JSONL、超时告警和查询。票书检查验证开票依据及行为票必填节。删除项为零。
门槛 ① 范围门和票书 lint 通过。② `python tests/mrg/verify.py` 退出 0，10 道门通过，票书正例 3 个、反例 6 个。真实 Muyu 查询也拒绝了当前存活工人的工作树。③ 首轮带票 Fast 和全量退出 0，黄金日志和 C1 哈希一致。④ 本票实合并由主控执行。
产物 专项 JSON 见 `build/mrg-tools/verify.log`。首轮带票日志为 `build/mrg-tools/fast.log` 与 `build/mrg-tools/full.log`。交付提交的对应日志为 `build/mrg-tools/fast-final.log` 与 `build/mrg-tools/full-final.log`，日志首行绑定提交头，末行记录退出码。
未确认 主控实际快进与移除工作树待验。Muyu 无法确认 liveness 时须由主控核查后显式确认。已有同名产物目录保留 main 的版本，工具按票书复制缺失目录。
关键数 tools 新增 2 个文件、净增 364 行，登记额度为 2 个文件和 400 行。首轮 Fast 98.505 秒，全量 114.356 秒。黄金日志 SHA-256 前缀 cb9ae7c4400f，C1 四种策略 240 局 SHA-256 前缀 f45e039f00f6。吞吐和峰值内存未测。
待决问题 主控从 main 检出调用票工作树内的 `tools/merge_ticket.py`，核对 main 头后传 `--expect-main`，并用 `--check-log` 指向票工作树中的 `build/mrg-tools/full-final.log`。

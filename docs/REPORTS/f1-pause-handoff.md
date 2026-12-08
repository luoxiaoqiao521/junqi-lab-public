# F1 课程流：暂停交接（2026-12-08，用户要求暂停）

## 状态
- 分支 `Toothless/integrate-f1`（工作树 `C:/Users/Admin/orca/workspaces/junqi-lab/integrate-f1`）＝ main `0278414` ＋ `Toothless/curriculum-plan`（计划、F1A/F1B/F1C 票、第三会话所加 R2/D1 票与 §5 自我提升核心）＋ F1a `0cddd16` ＋ F1b-1 `a9348fd`；棘轮已按 +287 产品行接纳；范围与 lint 通过。
- **全量 check 未完成**：用户暂停时主动终止（不是失败）。尚未快进 main。
- F1a：已完成；主控独立复算人谱样本逐字节一致（`eecc0898…`，913 局、94,066 行）；竞技场默认可见度逐字节不变。
- F1b-1：已完成（C++/Python ≤7.95e-7，P99 34.7 µs）。F1b-2（训练 V0）未开始，工人已停。
- 主控独立复算已核对：F1a 夹具、人谱样本。

## 明天按序
1. 在 integrate-f1 工作树先并入当前 main（main 已到 `e033c57`，仅 state 刷新；之后可能更多），范围基线移到 main 顶端。
2. `python tools/cpu_lock.py -- pwsh -NoProfile -File tools/check.ps1 -Ticket integrate-f1`；通过后通知 [468855] 与第三会话，再快进 main；主控保护文件由 [468855] 记录。
3. F1b-2：F1b 工作树并入 main、前移基线；把 `C:/Users/Admin/orca/workspaces/junqi-lab/f1a-positions/data/derived/f1/positions.jqvs`（及 `.json`）复制到 F1b 工作树的 `data/derived/f1/`；新开 Codex 工人按 `docs/TICKET_F1B.md` 第二段训练 V0。长跑改用 `tools/run_job.py`（J1 已在 main）。
4. F1c 按 `docs/TICKET_F1C.md`（证／估分离＋防死循环表）在 F1b-2 过门后派出。

## 待用户
- 合并为单一主控（三会话并行是今日分支冲突的根源）。
- GitHub 推送仍由用户在主导会话明确决定。

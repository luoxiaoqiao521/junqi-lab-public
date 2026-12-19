# B7 本机复核及恢复

只在 `D:/junqi-lab-b7` 的 `codex/b7-belief` 下执行。实验目录是 `D:/junqi-lab/build/b7`。主目录提供队列入口、已冻结的模型和自对弈库。所有状态以台账和队列清单为准，单独存在的文件不能证明作业完成。请勿上传本机数据、预测或网络参数。

## 只读复核

```powershell
Set-Location -LiteralPath D:/junqi-lab-b7
git status --short --branch
python -B tests/b7/fie/verify.py
python -B tools/check_scope.py --ticket b7 --head HEAD
python -B tools/agent_lint.py --receipt docs/REPORTS/b7.md
python -B tools/agent_lint.py --log D:/junqi-lab/build/b7/check.log
python -B D:/junqi-lab/tools/runq.py check D:/junqi-lab/build/b7/runs/s1w3/games.jsonl
python -B D:/junqi-lab/tools/runq.py check D:/junqi-lab/build/b7/runs/s2w3/games.jsonl
python -B D:/junqi-lab/tools/runq.py status D:/junqi-lab/build/queues/b7-confirm2.json
python -B D:/junqi-lab/tools/runq.py status D:/junqi-lab/build/queues/b7-confirm1-ready.json
Get-Content -Encoding UTF8 D:/junqi-lab/build/b7/STATUS.md
```

## 已完成作业与中断点

```powershell
python -B D:/junqi-lab/tools/runq.py check D:/junqi-lab/build/b7/runs/anchor2/games.jsonl
python -B D:/junqi-lab/tools/runq.py status D:/junqi-lab/build/queues/b7-j17800.json
python -B tests/b7/fie/verify.py
```

j17800 的 failed 状态应保留。核对 verify.py 返回的 extra_train=3400、unbatched_train=106。对应本轮新增局的两部分，均未用于正式候选。旧队列从 17800 起，直接重跑会与保留记录冲突。

如在新时间窗恢复相同的扩量试验，先核对本机 controller-02.json 的 106 个摘要、17906–18999 尚未生成，以及截止配置。下列为复用本次台账的后继入口，过期或已有输出会拒绝启动。每一步有自己的预登记，前一项必须取得有效回执，先检查熔断与时间余量，再决定下一步。

1. `python -B tests/b7/fie/extend.py register 17800` 根据保留摘要从 17906 做单局预检，续至 18649。联合封存 850 局。随后 `python -B tests/b7/fie/extend.py register 18650` 生成最后 350 局。
2. `python -B tests/b7/fie/more.py register` 只处理新增的 4,600 局。取得 INCREMENT_SEALED 后，`python -B tests/b7/fie/refit.py register` 固定 9,200 局重训双种子和各自的置换对照，校准仍只用原 400 局。
3. 仅在 wide01 增量至少 0.010 nat 且 H5_READY 时，才可对新签名运行一次 `& D:/junqi-lab/build/venv-train/Scripts/python.exe -B tests/b7/fie/gate.py register widegate wide01`。后续必须重新核对新鲜样本、检测能力、原生门与计时。主控原定的第三组筛选 10000–10449 本轮没有使用。5000–5449 的确认与 8500–8649 的锚点已经用完。

复算只用已封存的机对机记录和摘要，按裁判结果与换队位独立计算得分，按牌号分组。重复、错位、丢行、分母掺入计时局、未解释的熔断或输出和输入哈希漂移都会报错。另查主控更正原文摘要与每个新增训练文件。未执行的第一候选确认模板没有预登记行。不要直接运行模板，启动保护会拒绝它。组合已经用完该批确认牌号。首轮的八局复现保存在 `runs/repeat01/reproduced.json`，与正式计分分开。失败的原作业和成功的恢复作业均保留。

## 测试与本地重建

```powershell
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
& D:/junqi-lab/build/venv-train/Scripts/python.exe -B -m unittest discover -s tests/b7/fie -p 'test_*.py'
$env:CPATH=(Resolve-Path tests/hv3).Path
python -B tools/agent_lint.py --ticket b7
git diff --check 13e42605 HEAD
git diff --exit-code 13e42605 -- tools ops/complexity.json
```

整仓检查任务通过主目录的 runq 申请锁，子命令为 `pwsh -NoProfile -File tools/check.ps1 -Ticket b7`。临时命令环境给 c6h 特征头提供 tests/hv3 的 include 搜索路径。检查期间工作树根下的 build 和 dist 是仅供检查的临时目录联接，分别指向共享输出目录下的 check-build 和 check-dist。复核原结果无需创建联接。仅在本机的 `check.log` 首行提交号与目标提交完全相同且出现 CHECK PASS 时承认该次验收。检查只验证工程行为，棋力依据单独来自配对实战。

## 恢复边界

- 预登记、脚本快照、原始执行命令、输入哈希和终态分别保存在 `ledger.jsonl`、`runs/<名称>/src`、`D:/junqi-lab/build/queues/b7-<名称>.json` 与输出同名的 `.run.json` 中。每次恢复先用 `runq.py status` 看清单，再用 `runq.py check` 核对已完成输出。原数据、转储、网格和已完成牌号都不能覆盖。任何失败先记录事实和恢复原因。
- 计算截止时间为 UTC 2026-12-16 19:35:34、20:35:34、21:35:34，分别对应离线、原生与全部重算。过期作业不能重放。对局只在未用且预登记的下一波上继续，已判定结束的组不继续扩样。训练入口只在有新一轮实验设计与新截止时间时重新登记。新一轮独立候选需要新的输出名、签名和牌号。
- 队列内运行 `guard.py` 后才进入具体阶段。模型选择和校准入口是 `probe.py`、`curve.py`、`ensemble.py`，大数据版本另见 `extend.py`、`more.py`、`refit.py`。离线裁决、部署、对局分别使用 `gate.py`、`native.py`、`panels.py`。本轮没有需要续跑的对局。C0 仅有[后半局准备方案](C0-LATE.md)。

## 组合候选的本机交接

本机 `D:/junqi-lab/build/b7` 下的 `mixadj.exe` 和 `runs/mixadj/net.bin` 是实际参赛的一组。核对 `mixadj.build.json` 的构建参数和 `runs/mixadj/result.json` 中的签名、模型、程序及参考概率摘要。原始上限测试文件 mixfull.exe 仅用于成本校准。候选仍是实验对局程序，未注册到产品或现役清单。

|组成|冻结来源|如何复核|
|---|---|---|
|根信念|a01n4600/seed1 与 a01pair/seed2 的 model.pt|两个 SHA-256 见 runs/a01gate/config.json。seal.py 核对成员、参数和 h6 门，按固定次序写入 net.bin|
|校准|runs/a01vote/calibration.json|冻结温度 1.14，HV1 保留 0.015，校准后的两个 A01 合计两票，原 HV3 一票|
|叶子评估|tests/hv2/final.json 的 four_dark|term.py 核对 v1-1-gbdt 和四个源文件。term.cpp 给搜索传入 30.22 倍旗险差，关闭该项的同上限检查见 runs/mixadj/control.json|
|搜索|long_dark，宽 2、深 8、根宽 18，预算 65536|只有候选设置编译参数 /DB7_SEARCH_CAP=1496。HV3 保持 1930。运行时拒绝外部搜索、真值和模型覆盖变量|
|实战记录|runs/各波名/games.jsonl 与 summary.json|一局一行，每副恰有换队位 0 和 1。value.games_sha256 绑定该波文件，得分、计时与节点为同一候选截至本波的累计值。独立确认及锚点各自从零计|

```powershell
$bank='D:/junqi-lab/build/b7'
$entry=(Get-Content -Raw -Encoding UTF8 "$bank/runs/mixadj/result.json" | ConvertFrom-Json).value
if ((Get-FileHash "$bank/mixadj.exe").Hash -ne $entry.binary) { throw 'binary mismatch' }
if ((Get-FileHash "$bank/runs/mixadj/net.bin").Hash -ne $entry.model) { throw 'network mismatch' }
python -B D:/junqi-lab/tools/runq.py check "$bank/runs/mixadj/result.json"
python -B D:/junqi-lab/tools/runq.py check "$bank/runs/confirm2/games.jsonl"
```

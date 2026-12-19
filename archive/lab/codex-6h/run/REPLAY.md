# C6H 本地核验与续跑

在本票工作树根目录运行。实验输入、模型、局面、单局文件和队列清单只保存在本机。当前计时文件只读，过期后可以核验，不会自动开启下一段预算。

标准实验回执命令为 `python -B tests/verify/c6h.py`。当前预期退出码 1，最后一行的 `ol1_offline` 为 false，表示 OL1 未过离线门。退出码 2 表示证据无法核实。下面的独立完整性检查预期全部返回 0。新工作树没有本机实验文件，须在原工作树核验。

## 只读核验

```powershell
$lab = 'archive/lab/codex-6h/run'
$train = 'D:/junqi-lab/build/venv-train/Scripts/python.exe'
python tools/runq.py status
python -B "$lab/verify.py"
python -B "$lab/attribution_check.py"
python -B "$lab/joint_check.py"
python -B "$lab/old_path.py" check
python -B "$lab/audit_inputs.py"
python -B "$lab/scratch.py" --verify
& $train -B "$lab/test_stats.py"
& $train -B "$lab/test_joint.py"
python -B "$lab/test_plans.py"
python tools/check_scope.py --ticket c6h
python tools/agent_lint.py --ticket c6h
python tools/agent_lint.py --receipt docs/REPORTS/c6h.md
python tools/agent_lint.py --log build/c6h/check.log
```

`verify.py` 对全部输出调用 `runq.py check`，核对输入指纹、台账先后、预算、抽样顺序和归档的 [校验和](checksums.json)。两个已中止的 g3 清单和初版 4 号臂预期返回失败。旧队列里还会显示未执行的下游作业。通过的拼接作业读取两个旧前缀做对照，真正的训练输入只来自完整的 32 段。分类判定只读修复后的 3、4、5 号臂及其余原始完整臂。每个输出旁的 `.run.json` 含启动参数、哈希和 UTC 时间。各 `.build.json` 在对应本机可执行文件旁。原生程序生成的二进制副产物由下游输入哈希或逐局核对覆盖。

`attribution_check.py` 用整数半分、独立的标准库实现复算各臂均值、配对标准误、交互项与首两名差距。回放索引取固定顺序下各自首个可判的正例、反例和未改着例，只定位到本地自对弈的牌号与手数。脚本不会打印棋盘或暗子身份。

`joint_check.py` 独立复算身份损失与配对标准误，并按两次换队的原始计分重建 200 副的得分分布。每副得分取两局平均，分布从 0、0.25、0.5、0.75 到 1 依次排列。

## 中断时

```powershell
python -B archive/lab/codex-6h/run/monitor.py
python tools/runq.py status build/queues/c6-ol1-shards.json build/queues/headroom-matched.json build/queues/headroom-witness.json build/queues/joint-records.json build/queues/joint-fit.json
python tools/runq.py status build/queues/joint-probe.json build/queues/joint-screen.json
```

确认上一队列已停止，先记录非完整证据和下一步。只续当前已授权、仍能装入预算且没有判定的队列。OL1 对应 `python tools/runq.py run build/queues/c6-ol1-shards.json`，局部揭示修复对应 `python tools/runq.py run build/queues/headroom-matched.json`，旧路径核对对应 `python tools/runq.py run build/queues/headroom-witness.json`。联合原型取数和拟合分别对应 `python tools/runq.py run build/queues/joint-records.json` 与 `python tools/runq.py run build/queues/joint-fit.json`。完成作业由运行器跳过。已有失败清单时先保全现场，不把旧前缀并入新训练。生成牌局的原生程序拒绝覆写，半截牌局目录必须保留在隔离路径，新目录使用相同的预登记牌号，不能挑局或补样。不得通过改动 T0 继续跑。

离线通过后的隔离及出手检查对应 `python tools/runq.py run build/queues/joint-probe.json`，通过后 200 副筛选对应 `python tools/runq.py run build/queues/joint-screen.json`。已有判定的队列只核验。本次没有申请扩样。

全量工程核验在本票工作树运行 `pwsh -NoProfile -File tools/check.ps1 -Ticket c6h`。运行时保留完整标准输出和标准错误，记录当时 HEAD。原核验日志在 `build/c6h/check.log`。

本机首次全量检查在临时仓库执行 `git init` 时失败。Windows 测试恢复进程环境后，Git 仍收到配置项数量，但缺少注入的空值 `GIT_CONFIG_VALUE_0` 和 `GIT_CONFIG_VALUE_5`。单独运行该测试通过。仅在出现同样的缺值错误时，用下面的命令在独立子进程内排除这组配置，复跑完整检查。全局 Git 设置和 hook 保持原样。

```powershell
pwsh -NoProfile -Command '$env:GIT_CONFIG_COUNT=0; & ./tools/check.ps1 -Ticket c6h'
```

## 代码来源

- `scratch.py` 在空白工作树用库内 HV1–HV3 和 hv4-scratch 快照还原编译输入，补齐快照缺的每棋手叶子回调。训练脚本只把 PyTorch 线程数由 16 调到 32。使用 `scratch.py --verify` 核对既有输入。
- `build_leaf.py` 在本地生成 AVX2 头文件，保留原始标量推理。串行特征累加顺序、二进制布局与 LeafEnc 一致。未优化对照在标签 `pre-opt`，优化版固定 3×16×16。
- `prepare_dump.py` 拒绝缺失记录并过滤截断，`production_search.py` 仅移除未使用的缓存诊断哈希和计数。最终 g3 使用 `shards.py` 指定的相邻区段。中间的 `pool_dump.py` 和 `resume_dump.py` 只为解释中止回执保留。
- `dev_play.cpp` 调用冻结 HV3 生成开发局和诊断局，后续加入显式训练分区与线程池。原版诊断程序的源码在本分支 `5599b1d`。修复后的 `ct5.cpp` 沿用原分类真值钩子，调用 `matched.h` 做私有库存传播。只在诊断进程接受裁判状态。原失败的位置由 `old_path.py` 逐个复验。预登记路由见 [PLAN](PLAN.md)。
- [联合模型方案](JOINT.md) 的执行代码为 `joint_records.py` 和 `joint_plans.py`。棋子特征在 `joint_features.h`，训练标签只由 `joint_dump.cpp` 的裁判写入独立文件。`joint_train.py` 拟合，`joint_model.h` 为评估和对弈共用的 C++ 推理。切片在 `joint_score.py` 做最终关联。筛选统计读取本地 Git 对象 `4cce0c4:tests/hv4/screens.json`，不需要切换工作树。
- 本机编译遵循 `python build/scratch_voi/build.py <源文件名去扩展> <新标签>`，重建不覆盖原二进制文件。汇总测试不复写规则，不读任何人谱。

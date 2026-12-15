# HV1 本地棋手

本轮在 `tests/hv1` 内提供双明与四暗玩家、训练程序、裁判、对照和复核工具。产品代码无改动。

[本轮回执](../../docs/REPORTS/hv1.md) · [对局与时延明细](RESULTS.md) · [方法](METHOD.md) · [冻结选型](final.json) · [汇总证据](evidence.json) · [试验笔记](NOTES.md)

## 冻结版本

| 模式 | 比赛参数 | 身份模型 | 每步应手预测预算 |
|---|---|---|---:|
| 双明 | `even_open` | `weight4`，225 棵树 | 2,000 |
| 四暗 | `long_dark` | `weight3`，140 棵树 | 1,930 |

共同设置为身份残差系数 1.10，选择性搜索最多 8 层，重点展开 2 条应手，核心子节点上限 65,536。未启用额外的应手学习模型。双明和四暗的本机权重文件实测分别为 203,096 与 125,296 字节。预算单位、时钟和不确定性见方法说明。

## 在 C++ 中使用

从仓库根目录运行。按原项目 MSVC C++17 编译方式链接同一套核心，应用入口只需包含 `tests/hv1/frozen.h`。同一模式可共享只读模型，每盘每席各建一个玩家。以下片段中的观察均由外部裁判过滤，事件只有公开端点和碰撞结果。

```cpp
#include "tests/hv1/frozen.h"

// 在每盘的控制循环内使用
const hv::Bundle four_dark(true);   // false 为双明
hv::Player self(four_dark, initial_view);

// 每当轮到本席时调用。若本席先行，开局即可调用。
const jq::Move move = self.choose().move;

// 裁判每走完一步后对每席调用，含本席自己刚走的着法。
self.advance(next_view, public_move, public_outcome);
```

`Bundle` 的生命周期须覆盖所有引用它的玩家。它读取本机聚合先验 `opening.counts` 与 `final.json` 选定的模型，校验指纹，无需打开原始布局库或回放。实际运行示例和与比赛入口的逐步比对见 `package.cpp`。训练和比赛裁判需要本机已授权的布局库。所有训练中间物、权重、二进制、计时和逐局账本均留在 `data/derived/hv1/`，没有写入代码树。

## 核对本次运行

以下命令在项目根目录的 PowerShell 中执行。要求与项目现有环境一致，包括 MSVC、Python 3.12.0、NumPy 2.0.0。模型拟合另用项目现成的训练虚拟环境，实测为 LightGBM 4.6.0 及 NumPy 2.5.5。没有下载或安装新依赖。

```powershell
python -B tests/hv1/test_stats.py
python tools/cpu_lock.py -- python -B tests/hv1/validate.py verify hv1e
```

第二条检查实际启动参数、程序和输入摘要、四个席位的同队控制关系、全样本覆盖、重放一致性、隔离和汇总数。代码树里的 `evidence.json` 不含原始对局。只保留代码树时，可按以下步骤在具备原布局库的获准机器上复现。

## 从头复现

每一步都使用同一项目根目录。以下是首次运行的顺序，现有同名产物会被保护，已有本轮产物时直接用上面的复核命令。不要清空已有目录。为避免把第二次测量混入第一次，新的比赛可以另起一组程序和账本名。

```powershell
function Invoke-HvExperiment {
    $scriptName = $args[0]
    $rest = $args[1..($args.Count-1)]
    python tools/cpu_lock.py -- python -B "tests/hv1/$scriptName" @rest
    if ($LASTEXITCODE -ne 0) { throw 'HV1 experiment failed' }
}
function Invoke-HvFit {
    python tools/cpu_lock.py -- build/venv-train/Scripts/python.exe -B @args
    if ($LASTEXITCODE -ne 0) { throw 'HV1 fit failed' }
}

Invoke-HvExperiment build.py generate trainbin
Invoke-HvExperiment run.py train1 trainbin 0 96
Invoke-HvExperiment run.py train2 trainbin 96 160
Invoke-HvExperiment build.py extract features
Invoke-HvExperiment run.py sample3 features 160 x3
Invoke-HvFit tests/hv1/fit.py x3 weight3 140 54

# 增强应手模型仅用于开发对照和缓存一致性检查
Invoke-HvExperiment build.py choice_data choicetrain
Invoke-HvExperiment run.py source_choice choicetrain 160 weight3 act1
Invoke-HvFit tests/hv1/fit_choice.py act1 response1 55

Invoke-HvExperiment run.py train3 trainbin 160 480 quick 110 quick 110 weight3
Invoke-HvExperiment run.py train4 trainbin 480 640 cycle 110 champ 0 weight3
Invoke-HvExperiment run.py sample4 features 640 x4
Invoke-HvFit tests/hv1/fit.py x4 weight4 225 54
```

训练集按半开区间编号。早期 42 列对照可由 `Invoke-HvFit tests/hv1/fit.py x3 weight2 140 42` 重建。下列命令直接复用已冻结的 `final.json`。其中 `build`、`checks`、`matches`、`after` 只生成参数。`preflight` 要求所有独立检查均成功。`replication` 把新汇总写到本机派生目录，保留原回执。复跑指定的前两副只校验同轨，不进入估计。

```powershell
$series = 'replica'
foreach ($stage in 'build','checks','matches','after') {
    $steps = @(python -B tests/hv1/validate.py $stage $series)
    if ($LASTEXITCODE -ne 0) { throw 'Invalid schedule' }
    foreach ($line in $steps) {
        $tokens = $line.Split(' ')
        Invoke-HvExperiment @tokens
    }
    if ($stage -eq 'checks') { Invoke-HvExperiment validate.py preflight $series }
}
Invoke-HvExperiment validate.py replication $series
```

正式样本只使用冻结的整块账本。某批超时、早停或报错时保留部分证据，不能将它作为完整批次计分。重新运行的墙钟和二进制摘要可能不同。若源码、布局、模型或配置内容发生变化，启动器或汇总器会拒绝混用。

## 本轮检查范围

专项构建使用项目 MSVC C++17 选项并将警告视为错误。运行前检查与正式账本复核分开，详见 [检查输出](check.txt)。这次只在用户指定的实验目录内工作，没有写入全库任务定义、构建目标或状态文件，也未运行会生成范围外文件的整库 `tools/check.ps1`。

对新增源码调用仓库 `agent_lint` 的函数检查，9 个函数超过 60 行，另有 1 个测试头单独解析时报错。复检确认，`isolation.h` 使用测试裁判提供的 `ms` 和 `champion`，须先包含 `panel.h`。按实际调用方的顺序可通过解析，另计 1 个长函数，共 10 个。公开棋手入口 `frozen.h` 可独立作为首个头文件，`package.cpp` 就是这种用法。

注册时的实现封存在提交 `fc7c9cd`，正式账本只对应该版本。其后的提交已让测试头显式包含依赖，并拆分上述长函数。新摘要下的一致性检查（序列 `rf1b`）与封存账本逐字段一致，墙钟字段除外。由于源码摘要已变，`validate.py verify hv1e` 需在 `fc7c9cd` 的检出上运行。完整位置见 [检查输出](check.txt)。

## 复现时的文件格式

冻结摘要使用磁盘字节。本目录的 `.gitattributes` 只约束本目录，保留注册时的行尾格式。本机已用 Git 写入隔离的临时对象目录并重新读出，35 份源码与 JSON 逐字节一致（含补充诊断脚本）。仓库其余已有依赖仍须与本机原版本相同。手动格式化、转换行尾或更换配置会触发摘要检查。

## 复核补充对照

这几组只用开发牌，不改正式棋手、主表或冻结摘要。本机首组账本是 `hv1add_open` 和 `hv1add_dark`，第二组双明为 `hv1search_open`。第二组四暗的原尝试 `hv1search_dark` 和单副诊断 `hv1search_probe` 均因旧搜索断言提前退出，未计分。单独的 `retry.py` 核对原摘要，生成只允许该开发对照参数的临时裁判，放在本机派生目录。仅对旧搜索加新后验的对照方，遇到 `unsupported route before horizon` 时允许按原有机制重试一层。实际两处源码差异为这条异常处理和固定参数检查。原赛场文件和正式棋局均未修改。

如需从头复现，在原有训练和正式复核结束后用独立账本名执行。以下命令按本机当时的 `hv1e` 程序名列出。在空白的获准环境中重建时，将上文的 `$series` 设为 `hv1e`，并确保相应的输出名尚未使用。

```powershell
Invoke-HvExperiment run.py hv1add_open hv1e_arena play 0 even_open 110 weight4 0 even_open 0 1 528 80
Invoke-HvExperiment run.py hv1add_dark hv1e_arena play 1 long_dark 110 weight3 0 long_dark 0 1 528 80
Invoke-HvExperiment run.py hv1search_open hv1e_arena play 0 even_open 110 weight4 0 belief 110 1 608 24
python tools/cpu_lock.py -- python -B tests/hv1/retry.py
Invoke-HvExperiment run.py hv1retry_dark hv1retry play 1 long_dark 110 weight3 0 belief 110 1 608 24
```

已有账本时只需复核，例如 `python tools/cpu_lock.py -- python -B tests/hv1/score.py hv1add_open`。每次只给一个完整账本名。四暗补充诊断的修订账本名为 `hv1retry_dark`。它不进入 `validate.py verify hv1e` 的正式样本。

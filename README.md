# 军棋研究台 (junqi-lab)

军棋研究台是一个四国军棋**四暗**模式的 AI 研究项目：四人两队，开局各席只知道自己的布阵，之后靠走子、公开战果和司令阵亡后的亮旗推断暗子。目标有两个：一是棋力，以固定的外部标尺衡量；二是为真人对局提供练习建议，指标定为与强手着法的前 k 一致率。

现役最强棋手建立在开源项目 [DeepJunqi](https://github.com/JimZhouZZY/DeepJunqi) 之上（见[来源与致谢](#来源与致谢)）。本仓库存放评测、实验、诊断工具和全部决策记录；训练与推理代码在 DeepJunqi 的分叉中（`lab` 分支，见[项目架构](#项目架构)）。早期自研的规则核心、搜索引擎和离线复盘工具仍在仓库中，作为锁步校验与历史对照。

## 战力

所有比较均为换边配对对局（同一布局、两队互换），得分按胜 1、和 0.5、负 0 计；晋升须在新种子上通过序贯检验（GSPRT，0 对 +20 Elo，α=β=0.05，上限 900 局）。

| 版本 | 内容 | 对上一冠军 | 对外部锚 DeepJunqi gen18118（贪心） |
| --- | --- | --- | --- |
| HV11 | 自研：信念采样搜索 + 学得价值项 + 原则过滤 | — | 0.020 |
| HV12 | 自研：从零训练的策略网络（PPO） | 0.605 ± 0.013（对 HV11） | 0.073 |
| HV13 | DeepJunqi gen18118 原样（贪心） | 0.927 ± 0.008（+440.7 Elo） | 0.500（即锚本身） |
| **HV14** | DeepJunqi gen18118 + 本项目微调（自有 PPO 循环 `tests/p3b/ppo.py`，3,296 局） | **0.547 ± 0.014（+32.9 Elo）** | **0.547** |

完整阶梯见 [`ops/ladder.jsonl`](ops/ladder.jsonl)，各杠杆的累计收益与通过率见 [`docs/findings/`](docs/findings/)。

**信息上限（诊断，非实战）**：裁判把敌方真实身份写入 HV14 的候选集后对原版 HV14，知道全部敌子得 0.962（约 +560 Elo），只知道敌方司令位置得 0.758（约 +199 Elo），只知道敌方炸弹位置得 0.752（约 +192 Elo），只知道军旗位置得 0.525（未检出）。这是完全信息的价值上限，其中只有一部分可由更好的推断取得；拆分方法见 [`docs/findings/belief.md`](docs/findings/belief.md)。

## 项目架构

| 位置 | 职责 |
| --- | --- |
| DeepJunqi 分叉 `lab` 分支（不在本仓库） | 规则裁判 `four-dark-v1`、行棋与布阵网络、训练器 `move_train`、信念网络与推理时搜索。本项目只在 `lab/` 下加座位接口、对局驱动与记录格式。 |
| `tests/p3b/` | 基于 DeepJunqi 的评测与诊断：配对评测 `eval_dj.py`、面板 `panel.py`、信息上限钩子 `oracle.py`、信念信息审计 `bomb_info.py`、检查点转换 `dj_convert.py`。 |
| `tools/` | 运行计划闸门 `plan.py`（预期效果、可检出效果、参考配置偏差、停止线）、晋升 `promote.py`（GSPRT、隔离测试、外部锚）、批准项登记与核验 `approved.py`、训练面板 `datapanel.py`、发布检查 `publish_check.py` / `publish_export.py`。 |
| `ops/` | 阶梯 `ladder.jsonl`、运行计划 `plans/`、批准项 `approved.json`、预测对实测 `calibration.jsonl`、参考配置 `reference/`。 |
| `docs/` | 分主题的发现页 `findings/`（现行取值、证据、失败记录）、决策记录 `decisions.md`、方向方案 `PLAN_DJBASE.md`、规则差异 `DIFFS.md`。 |
| `core/` `observe/` `belief/` `strategy/` `sim/` | 早期自研 C++ 规则核心与搜索引擎（HV1–HV11）；现仅作锁步校验与历史对照，冻结不再开发。 |
| `web/` `start-mvp.ps1` | 早期离线复盘与对局工具（见 [`docs/PROJECT_GUIDE.md`](docs/PROJECT_GUIDE.md)）。 |

## 运行

环境：Windows 10，AMD Radeon RX 7800 XT，ROCm 版 PyTorch 2.15（gfx1101）。ROCm 下须设 `TORCH_BLAS_PREFER_HIPBLASLT=0`，否则矩阵乘法落到低效内核（fp32 约 1.8 → 8.5 TFLOPS，bf16 可达 35–50 TFLOPS）。DeepJunqi 面向 CUDA 的 Python 代码在 ROCm 下可原样运行；其 CUDA 批量裁判未移植。

```powershell
# 训练面板（开始 / 暂停生产训练与面板评测）
python tools\datapanel.py
# 配对评测：候选对对手，各 N 副换边对局，DeepJunqi 规则（含跳过）
python tests\p3b\eval_dj.py <candidate.pt> <pairs> <seed0> <opponent.pt>
# 运行计划检查（后台长跑须先通过）与晋升
python tools\plan.py check <plan-id>
python tools\promote.py --help
```

后台或长时间运行须在 `ops/plans/<id>.json` 写明问题、参考配置与偏差、预期与可检出效果、实测吞吐、停止线，否则启动被拒（`tools/guard.py`）。

## 模型权重

本仓库不含任何权重或检查点。DeepJunqi 的发布权重以 CC BY-NC-SA 4.0 授权，须从其[原仓库](https://github.com/JimZhouZZY/DeepJunqi)获取。HV13、HV14 及由其派生的检查点属于 DeepJunqi 权重的改编作品，只能在同一许可证（署名、非商业、相同方式共享）下使用与分享，本仓库不分发。

## 来源与致谢

| 部分 | 来源 | 许可 | 本项目的使用与改动 |
| --- | --- | --- | --- |
| 规则裁判、网络结构、训练器、信念网络、推理时搜索、评测工具 | [DeepJunqi](https://github.com/JimZhouZZY/DeepJunqi)，JimZhouZZY 等 | 代码 Apache-2.0 | 在分叉中原样使用；本项目只加 `lab/` 接口层，自有评测与诊断代码在本仓库，通过导入调用，不复制其源码 |
| 行棋权重 gen18118、信念权重 v4 | DeepJunqi 发布权重 | CC BY-NC-SA 4.0 | HV13 为原样；HV14 为本项目在其上继续训练（改编） |
| 方法：自博弈 RL、布阵网络、信念网络与测试时搜索 | Ataraxos（经典 Stratego）：[论文](https://www.nature.com/articles/s41586-026-11036-y)（DeepJunqi README 所引）及[补充材料 arXiv:2511.07312](https://arxiv.org/abs/2511.07312) | 论文 | DeepJunqi 的四暗设计参照其方法 |
| 研究思路参考 | PerfectDou（[arXiv:2203.16406](https://arxiv.org/abs/2203.16406)）、KataGo（[arXiv:1902.10565](https://arxiv.org/abs/1902.10565)）、Maia（KDD 2020）、piKL（[arXiv:2112.07544](https://arxiv.org/abs/2112.07544)） | 论文 | 仅作方案依据，未使用其代码 |
| 早期规则核心、搜索引擎、评测与流程工具 | 本项目 | Apache-2.0 | 自研 |
| QQ 平台对局回放、人类布局库 | 本机资料 | 不公开 | 仅用于规则核验与本机研究，从不上传；玩家名与账号不出本机 |
| 军棋教程书籍、勇芳军棋迷数据 | 第三方 | 受版权保护 | 不上传；勇芳军棋迷程序从不运行 |

部分代码与方案在 AI 助手（Claude、Gemini）协助下完成，全部经本项目的测试与评测检验。

## 许可证

本仓库自有代码以 [Apache License 2.0](LICENSE) 授权（Copyright 2026 junqi-lab contributors，致谢见 [NOTICE](NOTICE)）。
DeepJunqi 代码按其仓库的 Apache-2.0 授权；DeepJunqi 发布权重及由其派生的权重（HV13、HV14 等）适用 CC BY-NC-SA 4.0（署名、非商业、相同方式共享），不在本仓库，也不因本仓库的许可证而改变。QQ 对局回放、人类布局库、教程书籍与其他第三方资料不在本仓库，不受本许可证覆盖。

## 相关文档

| 主题 | 文档 |
| --- | --- |
| 现行取值与证据 | [训练](docs/findings/training.md) · [搜索](docs/findings/search.md) · [信念](docs/findings/belief.md) · [布阵](docs/findings/setup.md) · [评测](docs/findings/eval.md) · [硬件](docs/findings/hardware.md) |
| 方向与决策 | [基于 DeepJunqi 的方案](docs/PLAN_DJBASE.md) · [决策记录](docs/decisions.md) |
| 规则 | [与 DeepJunqi / QQ 的规则差异](docs/DIFFS.md) |
| 发布 | [上传前检查](docs/PUBLISHING.md) |
| 早期离线工具 | [项目结构与接手指南](docs/PROJECT_GUIDE.md) |

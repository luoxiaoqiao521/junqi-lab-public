# 协调方交接说明（给 Antigravity，用于指挥 codex）

2026-12-06 协调协议与证据归档。现役派发见[现行规则](../ops/HANDOFF.md)和[派票模板](DISPATCH_TEMPLATE.md)。

## 1. 总任务

离线研究 QQ 四人暗棋（四暗）。主线目标：
**在规则与信息边界可信的前提下，验证固定预算内相对冻结基线的团队得分增益。**

- 棋力标尺是冻结的 `grandmaster_v3`（SHA-256 前缀 `3a6bf250`）。
- 评测口径一律引用 [EVAL_PLAN.md](EVAL_PLAN.md)，**不得新造统计口径**。
- 不承诺全局最优、QQ 段位或真人胜率。QQ 兼容性**全程 pending**，任何取值不得标为 QQ 已确认。

## 2. 已完成并合并（不要重做）

| 票 | 内容 | 关键产出 |
| --- | --- | --- |
| C1 | 抽出 `belief/` 层，使 `strategy/` 能合法到达公开证据推断 | 6 个头文件；`sim/` 保留薄适配器 |
| C2 | 棋手接入硬层，接触项由常数改为掩码下期望 | 新策略 `flag-route-evidence` 使用库存加权 |
| C3 | 人谱槽位先验与相容检索校准 | 先验 NLL 1.9586；**检索不成规模**，8 子暴露后 94.6% 回退 |
| C4a | 可选槽位先验 × 否决 2×2 析因 | 不亮旗 F1 [+2.08, +25.52]pp，F2 [−1.56, +1.56]pp，该档 A01−A00 [0.00, 0.00]pp |
| C5 | 全明诊断台 + ≤6 子精确判定器 | 已知碰撞分支首次被执行（全明 21,445 对四暗 0）；两道封存残局夹具 |
| C5b | 四暗全明视角归因台账 | 信念缺口 96.81% 对 10.06%；**611 次可避免撞雷对 2 次信息代价** |

## 3. 不得漂移的冻结数值（每票验收都要核）

| 量 | 值 | 用途 |
| --- | --- | --- |
| 黄金日志 seed 42 | `cb9ae7c4400fff3eed6baaa83fc45486b2628d2a91878c04b292aa043e07bc7d` | 任何重构后必须不变；夹具在 `tests/golden_seed42.sha256` |
| 四策略审计基准 | `docs/review_inputs/c1-audit-baseline.jsonl`，SHA-256 `f45e039f…` | 现役策略行为不变的逐字节证据 |
| C2 证据策略审计 | `docs/review_inputs/c2-audit-evidence.jsonl` | **无先验文件时必须逐字节复现**，保证发布不依赖研究数据 |
| 轨迹手数 | `flag-route` 17,877；`flag-route-evidence` 17,644 | 确定性复原的硬门槛 |

## 4. 现役队列（经审计修订）

派发顺序以 [ops/state.json](../ops/state.json) 的 `p0_queue` 为准。各项细节、成本与最小可证伪第一步见
[BACKLOG.md](BACKLOG.md) 与 [待办审计](REPORTS/backlog-audit.md)。

- **P0-3 兑现诊断**：0 新对局，重放既有 120 局约 3 分钟。
  先验证"兑现窗口是否真的存在"，再谈怎么修。
  **禁止用之后的终局回写「当时已有优势」。**
- **P0-2** 只做「下一个**实际**敌席可否反吃」，用原生合法席序含暂堵与跳席。
  需解决 `core/state.cpp:94`–`:107` 与 `belief/collision.h:58`–`:64` 的口径差异。
  **到场能力不自动带来队分**：已有 690/768 对 0/768 而队分未改善的反例。
- **P0-1 是有门槛的监督试验，不是训练票**。实局 0 根 ≤6 子、合成短钟仅 24 根，
  监督是否足够须先验证再谈训练。

## 5. 五条硬约束（违反即退回，不接受「基本满足」）

1. **红线 1：不接 QQ 在线客户端。** 不读取、控制、抓包或截屏识别，不写联动代码。
   真人资料只能是用户赛后手动导出的 `.jgs`。
2. **信息隔离（编译期）**：`belief/**` 与 `strategy/**` 的 include 传递闭包不得出现
   `core/state.h`、`observe/filter.h` 或 `sim/**`；两者全文不得出现
   `State`、`StateView`、`StepInfo`、`ExitReason`、`Result`、`IdentityVisibility`、
   `Json`、`DecisionScorer`、`SeatDecision`、`SimulationPolicy`。
   由 `tools/check_engineering.py:22` 强制，**不得放宽该断言、不得给白名单例外**。
3. **真值派生量的唯一合法位置**：复盘里只能作独立诊断对照，
   **不得作为「必须对真值不变」的标注的输入**。判定器只有在 `M_known` 已把全部存活军衔
   定为单值且可解时，才可覆盖公开口径。详见 [决定](decisions.md)。
4. **防循环**：不得用某评估器产出的标注去训练同一评估器。
   C5b 实测：用棋手自己的评分器判它自己，planning error 从 46.62% 降成 3.27%——那是自我一致，不是质量。
5. **数据边界**：`data/raw/`、`third_party/`、`QIPAN/`、`新建文件夹/`、`Layout library/` **只读**；
   衍生物只落 `data/derived/`，不提交、不上传、不进发布包；
   不得含昵称、账号、文件名、路径、日期；原谱内容不得进入模型上下文、终端输出或回执。

## 6. 工作协议

- **单任务串行，不派生并行工人。** 一张票一个 `codex/<ticket>` 分支，验收后由主控决定合并。
- 每票先写 `ops/task.json`（`id`、`baseline`、`allowed`、`preexisting_untracked`），
  `tools/check_scope.py` 必须 PASS。**接单方不得自行修改 `allowed` 或 `baseline`**，缺路径要问。
- 预算由 `tools/check.ps1` 核验；回执按[格式 R](DISPATCH_TEMPLATE.md#格式-r)。
- **结果不是验收条件，做法是验收条件。** 棋力区间跨零就写跨零，
  不得把「增益」写进验收门槛——那会逼出挑样本，项目明令禁止。

## 7. 验收时协调方应自己复核的命令

每票用当前分支构建复核。全量 `tools/check.ps1` 已含黄金日志与四条审计逐字节门禁。只复核四条审计时可用 `python -B tools/integration.py --audit-only`。

```powershell
pwsh -NoProfile -File tools/check.ps1
python -B tools/state.py --check
$baseline = (Get-Content -Raw ops/task.json | ConvertFrom-Json).baseline
git diff --name-only "$baseline..HEAD" -- strategy/ belief/ core/ observe/ sim/
```

运行全量检查或 `tools/build.ps1` 后，用 `python -B tools/state.py --write` 刷新状态。
脚本现场重跑冻结探针。快照记录生成时的本地 main SHA。记录与当前 main 的 SHA 相同即可通过 SHA 校验。若记录指向当前 main 的祖先，区间内每个提交都必须只改 `ops/state.json`。其他字段仍须逐项一致。合并或更新范围后，由主控在交接所用的分支刷新快照。

## 8. 已经犯过的五个错（最有价值的交接内容）

这五个都是主控的判断错误，都由接单方在执行中发现。请预期还会有第六个。

1. **把空操作当成有实质内容的因子。** 不亮旗面板的 A01−A00 为 `[0.00, 0.00]`pp，
   整体 F2 为 `[−1.56, +1.56]`pp。两臂候选规模有差异，逐手与域外等价仍待验证。
   析因设计分开测出了人谱先验的收益。见[待办审计](REPORTS/backlog-audit.md)。
2. **指标口径混淆。** 把「12 次非工兵撞可见雷」读成普通子自杀；按军衔拆开后是
   工兵 109、炸弹 12、**普通子 0**。拆分前的结论是错的。
3. **自相矛盾的裁定。** 要求判定器覆盖类 2，同时要求类 2 标注对真值不变——
   判定器是完全信息求解器，两条不能同时成立。
4. **因果结论超出测量范围。** 把 0.11%/1.33% 的窄口径读成「问题几乎与隐藏信息无关」；
   同批 96.81%/10.06% 的缺口差与 C4a 的先验增益直接反驳该推论。
5. **引用自己的旧数字时串档。** 把 C2 的 384 局 1,032 秒当成 C4a 的 768 局（实为 2,024 秒）。

派发时引用本节，明确要求**「假定票里有错来执行」**。与回执不符就标出来，写清证据与影响。

## 9. 需要用户另行授权的事（不要自行开工）

- 把检索书或任何研究数据打进发布包。
- `Layout library/`（2,183 文件）作为先验来源立项——用户已同意**按本项目自己的方式分类，
  不采用素材内部命名**，但解析器与口径仍需单独开票。
- 任何在线对局联动（红线 1）。
- 扩展棋盘或子力变体（会废掉全部冻结基线与黄金日志）。
- 安装依赖、联网下载、修改全局配置。

## 10. 指向

- 排期与成本：[BACKLOG.md](BACKLOG.md) · [待办审计](REPORTS/backlog-audit.md)
- 规程与红线：[AGENTS.md](../AGENTS.md)
- 已定事项：[decisions.md](decisions.md)
- 评测合同：[EVAL_PLAN.md](EVAL_PLAN.md)
- 工程纪律：[ENGINEERING_RULES.md](ENGINEERING_RULES.md)
- 现役状态：[ops/state.json](../ops/state.json)
- 派票与证据：[派票模板](DISPATCH_TEMPLATE.md) · [回执索引](REPORT_INDEX.md)
- 战术路线：[战术词汇表](REPORTS/tactic-vocabulary-groundwork.md)（belief → L1 → L2 → L3 → L4 → L5）

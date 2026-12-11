# HB 真值使用清点

基线 `cca0c3e`。A 为真值逐着裁决，B 为逐世界全明求解，C 为整局标量，D 为公开裁决、显式全明对照或独立监督。按读入口、裁决和消费者一起核对。

| 锚点 | 类别 | 消费者 | 处置 |
| --- | --- | --- | --- |
| `tests/bl/library.cpp:37–69,125–151`、`tests/bl/run.py:56–89` | A | BL C2。D1 真值筛根、J1 复用 | 本票改，旧筛根仅服务事后列 |
| `tests/bl/library.cpp:93–105`、`sim/immediate_win.h:84–105` | A | BL 四暗 W1b 计数 | 本票改，保留事后列 |
| `tests/j1_judgment.cpp:60–86`、`tests/j1_bench.py:222–286`、`tests/j2/verify.py:156–171,266–277`、`tools/judgment_pairs.py` | A | J1 根筛选、确定性证明标签和 J2 历史判断门。配对工具接收已标记的行 | 历史事后。C20 禁止用作当前逐着门 |
| `sim/search_player.h:58–68,85–112`、`belief/world_sampler.h:60–82` | B | J2 激活及逐世界证明总分，同队其他席在证明中可据暗子行动 | 本票夹具与诊断。选着改造另票 |
| `sim/review_taxonomy.h:148–167,207–224,239–250` | A、D | 复盘 `value_preserving`、实际雷身份。公开等价值和 `planning_error` 独立。雷例与不确定代价还用已发生的碰撞 | 事后列。复盘口径另票 |
| `tests/d1/diagnostic.h:105–126`、`tests/d1/autopsy.cpp` | A | D1 回放证明类诊断、失误原因统计 | 事后列，口径迁移另票 |
| `tests/r2/diagnostic.h:113–136,159–201`、`tests/bl/library.cpp:166–167` | A、D | R2 真值重复标记。BL C6 摇摆使用实际落子后的公开投影、结算和轨迹身份，真值重复字段独立 | 真值重复和实走后诊断均留历史研究。C6 的事前反事实口径另票，不计入 HB 可证错着数 |
| `tests/f1a/positions.cpp:53–77`、`experiments/f1/train.py:113–137` | A | TS 值及其评估对照。V0 输入为全明特征 | 证明值事后列，V0 受 C17 限制 |
| `tests/f1a/positions.cpp:49–77,99–149`、`experiments/f1/samples.py:38–43`、`experiments/f1/train.py:149–158` | C | V0 全明整局回归。固定手号取根、训练用平均标量损失、逐候选比较不适用、按源剔除并记截断 | C18 条件落实在训练加载处。人谱输入另有 H1 可复盘性抽样，结论限冻结人谱 |
| `sim/archive_curriculum.h:71–129`、`sim/parent_update_audit.h:61–108`、`sim/draw_branch.h:28–105`、`sim/goal_followthrough.h:56–104` | C | 固定续走或配对分支的实际整局结果 | 实验统计。只可在报告预先选根、按候选记截断且只用聚合标量时复用为训练目标 |
| `tests/deadline_conversion_labels.h:70–128`、`tests/deadline_dark_broad_pairs.h:17–63`、`tools/export_deadline_learning_pairs.py:32–99`、`tools/export_early_deadline_teacher_pairs.py:47–115`、`tools/credit_window.py:48–109` | A、C | 历史续局逐根比较、老师对、配置信用。保留终局与未完成的配对证据 | 逐根偏好只作事后诊断。整局统计可复用，训练须核对逐候选截断与选根。旧门迁移另票 |
| `tests/wave11_search.h:37–126,138–168`、`tests/m2_value_search.h:137–190`、`tests/stepa_forks.h:28–70,110–140` | B、C | 历史构造世界选着、搜索蒸馏及实战差分。逐席观察输入仍须区分世界内续策和使用状态真值估值 | 逐世界最优仅诊断，整局标量按 C20 条件核对。另票 |
| `tests/deadline_rollout.h:104–153,193–224,248–283`、`tests/deadline_dark_info_audit.h:26–41,167–185`、`tests/deadline_dark_search_budget.h:84–125` | B、D | 历史假设盘续走和真值叶估值，另有搭档可见／全明诊断臂 | 全明诊断单列。四暗真值叶估值另票，无 T1 产品消费者 |
| `tests/public_policy_generation.cpp:317–393`、`tests/public_full_continuation.h:39–98`、`tests/public_teacher_replies.h:60–92` | A、C | 历史世界偏好、若干固定根的轨迹比较。固定候选和席位是口径的一部分 | 逐根优劣入事后列。全局保留独立统计，训练迁移另票 |
| `sim/ladder.h:138–151,193–218`、`tests/deadline_leaf_teacher.h:3–40`、`tests/deadline_reply_window_learning.h:16–44`、`tests/full_information_endgame_bench.cpp`、`tests/j2/replay.h:48–58` | D | 显式全明梯子、历史全明训练、证明器一致性对照。固定真实全明输入 | 仅全明域。不供四暗逐着门 |
| `tests/m2_belief_trial.h:6–37,148–164`、`tests/k1_posterior_replay.h:100–146`、`tools/chain_h_intake.py:100–145` | D | 身份监督、后验校准、封存入口。身份真值只作监督或归档 | 按现役规则和本机保管，非逐着标签 |
| `start-mvp.ps1:2–9,67–73`、`sim/main.cpp:72–74`、`sim/branch.h:89–95`、`sim/decision.h:37–38,47–71,82–94,143–160`、`sim/public_reply_history.h:26–52`、`strategy/flag_objective.h:61–87` | D | 四暗 T1 实选。观察过滤、共享结算和布局先验进入计分。W1 的同一着跨身份证明为全称条件，W1b 仅在所有在场身份可见时运行。J2 钩子未启用 | 无需。T1 无 A/B，不触发段一停点 |
| `tests/bl/library.cpp:134–142,152–165`、`tests/bl/predicates.h:22–42`、`sim/immediate_win.h:73–80` | D | BL C1、C3–C5、C7。真值帧经观察和公开结算投影 | 无需。公共证据强度与 C2 分开 |
| `sim/selfplay_arena.h:186`、`tests/inv/proofs.h:87–97`、`tests/fd/feature_coverage.cpp:28` | D | 全明取样门、证明反证、规则朝向覆盖 | 只用于各自试验或夹具 |

封存来源核对。H1 脱敏回放封存与聚合封条由 `tools/chain_h_intake.py:211–240` 写出。PE 使用 H1 及 632 条冻结 T1 轨迹（`tests/pe/run.py:35–50`）。BL 使用 J1 面板、33 个历史标签块、33 个历史 T1 选着块（`tests/bl/run.py:36–89`），以及 D1 重建清单和 10 个带先验轨迹块（同文件 94–107 行）。原 J2 预检核过 J1 标签封条（`tests/j2/verify.py:64–84`）。本轮 J2 诊断使用 J1 冻结根、面板、相同回放与 BB 模型，固定参数沿用 `tests/j2/verify.py:25–46`。间接序列化输入按各入口核验封条。

复算用带票检查构建 `build/bl_library.exe`。从当前工作树在 CPU 锁下运行 `python -B tests/hb/recount.py <封存所在工作树> build/bl_library.exe build/hb/recount-final-a.json`，再把输出名改为 `recount-final-b.json`。以同样方式运行 `python -B tests/hb/diagnostic.py <封存所在工作树> build/bl_library.exe build/hb/j2-diagnostic.json`，最后运行 `python tests/verify/hb-hindsight-labels.py`。新的输出路径必须尚不存在。

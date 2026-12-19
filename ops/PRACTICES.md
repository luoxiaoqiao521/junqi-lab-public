# 做法与方向登记

**2026-12-19 起已由 ops/approved.json 取代（机器可查：已执行项附检查命令，tools/approved.py verify）；本文件只作历史查阅。**

现在怎么做事、哪些研究方向开着或关了的唯一清单。按主题就地修改，不按时间追加；带日期的证据仍记 docs/decisions.md（只追加，不进启动阅读）。

维护：
1. 改做法就改那一行（状态、内容、源）；同一规则只在此写全文，别处只引编号。
2. 新做法先记 [试行] 并写"复审："（触发几次或到哪天、凭什么判）；复审后改 [现行] 或 [淘汰]。
3. 淘汰的留一行写"换："，防止重试；方向封顶或关闭写"重开："（什么新证据值得再试）。
4. 复盘（疏漏／不足／改进）、合票、关闭方向、用户裁定后当场更新；超过 150 行先合并或删最旧的淘汰行。
5. 冲突以 AGENTS.md 与用户裁定为准；未裁定的写入末节"待裁定"。tools/forward_state.py 校验格式与出处，计数写进 CONTINUE。

格式：`- 编号 [状态] 内容 | 因：理由或证据 | 源：文件[:行] | 复审：／换：／重开：`。P 为做法（现行／试行／淘汰），D 为方向（开放／封顶／关闭／待用户）。

## 续跑与交接
- P01 [现行] 重启顺序：ops/LEAD.md（谁是主干，非主干只读）→ `python tools/runq.py status` → ops/CONTINUE.md 下一步 → 本文件 | 因：三套入口曾各自过期 | 源：ops/LEAD.md、docs/decisions.md:1374
- P02 [现行] 同一时刻只一个主控会话提交 main；分叉会话在 codex/ 分支与独立工作树做，合并交主干 | 因：并行会话曾重复派工、写未提交条目 | 源：ops/LEAD.md、docs/decisions.md:988
- P03 [现行] 会话中写的分析脚本先落盘再用；重算只经 runq 队列（build/queues/*.json） | 因：会话关闭丢了运行与内联脚本 | 源：docs/decisions.md:1370
- P04 [试行] 中断后已完成作业由 runq 跳过，半截作业整作业重跑、半截另存；留出账本中断换新标签重跑 | 因：统一三种说法（P91） | 源：tools/runq.py、docs/decisions.md:1336 | 复审：首个超过 20 分钟的作业中断时，看整作业重跑是否浪费过大，过大则加行级续跑
- P05 [现行] 关机或限时前在块边界停并记续跑命令；删工作树前确认工人已结束，先复制 build/<票> 与 data/derived 产物 | 因：折外模型曾随强删丢失 | 源：docs/decisions.md:1248、docs/decisions.md:631
- P06 [现行] 只有最终输出可入 decisions.md（以 runq check 为准），半截数须标"部分" | 因：D3 曾引用 257/500 半截数 | 源：docs/decisions.md:1365
- P07 [现行] 关闭票的票书、JSON、回执迁入 archive/ 并记台账 | 因：活动目录只留现役票 | 源：docs/decisions.md:616
- P08 [试行] 会话启动钩子打印主干租约、最近提交、队列状态与入口是否过期 | 因：重启即读状态再对账 | 源：.claude/settings.json | 复审：三次重启后看 Muyu 会话是否触发；不触发则把命令写进 CONTINUE 首行

## Claude 运行适配
- P70 [试行] 超过一个回合的运行一律 `runq run --detach`：脱离会话进程，会话结束不杀，日志在队列文件旁 | 因：会话关闭曾杀掉 D3 与次优着基线 | 源：tools/runq.py | 复审：下次会话中断后核对脱离队列是否照常跑完
- P71 [现行] 等结果用"进程结束即通知"的后台命令或判定行检查，不轮询文件大小，不把会过期的监视器当唯一信号 | 因：曾因条件写错提前返回，监视器 30 分钟即过期 | 源：tools/runq.py
- P72 [现行] 回合结束前把未完事项就地写进登记、队列或 CONTINUE，不只留在对话里；更好的想法任何人写进 docs/BACKLOG.md "提议"节，主控每完成一步审一次 | 因：会话被总结或关闭后对话内状态丢失 | 源：ops/CONTINUE.md
- P73 [现行] 判定入档后把队列文件移到 build/queues/done/，status 只列在跑的队列 | 因：旧队列因脚本改动显示过期，误跑会重训 | 源：tools/runq.py
- P74 [现行] 复制或分叉会话先 ListAgents 找主干并用消息协调；后台通知只回发起会话，复制会话不等它；脚本输出中文时设 PYTHONIOENCODING=utf-8；每个工作树只有一个所有者会话，其他会话只读并发消息（2026-12-16 RQ3 撞车后加） | 因：分叉会话收不到原会话通知；GBK 控制台报错中断 | 源：ops/LEAD.md、.claude/settings.json
- P75 [试行] 提问一次批量、每项带默认；P65 以外的事项不等回复，按默认继续并在摘要里写明 | 因：用户不愿逐步确认 | 源：docs/decisions.md:605 | 复审：一周内用户推翻默认 ≥2 次则收紧

## 运行与算力
- P10 [现行] 每次运行 ≤60 分钟且出判定；60 分钟是上限不是目标 | 因：用户不接受 6 小时运行 | 源：docs/decisions.md:1184、docs/decisions.md:1200
- P11 [现行] 队列跑前写问题、"结果→下一步"、检出力 n≥(2·sd/效应)² 与预算，不全即拒跑 | 因：D3 的 5 着臂检出力不足 | 源：tools/runq.py
- P12 [现行] 每个输出旁记可执行、模型、输入的 SHA-256；临时构建另有 <tag>.build.json 记源码哈希 | 因：结果须能追到程序 | 源：tools/runq.py、docs/decisions.md:1374
- P13 [现行] 重算一律在 cpu_lock 内，runq 按 32 线程成波；中止持锁作业用 taskkill /T 杀整棵树 | 因：只杀子进程曾空等并丢局 | 源：docs/decisions.md:454、docs/decisions.md:1134
- P14 [现行] 长作业可用 runq 或票内运行器（tests/<票>/run.py），必经点是 tools/cpu_lock.py 的 JUNQI_EV_ROW（EV 表现在行／开放探针／infra／data）；run_job 只留给旧票 | 因：两个运行器并存无主次；2026-12-18 P11 经票内运行器绕过 runq 功效检查，检查改挂 cpu_lock | 源：tools/runq.py、tools/cpu_lock.py | 复审：持锁记录按行汇总的耗时用于校正 EV 表"时"列
- P15 [现行] 预算以节点为主（同种子同预算可复现），同时间核对必报 | 因：墙钟随负载变 | 源：docs/decisions.md:1150
- P16 [现行] 先测上限再建造：每代第 0 步做分层神谕余量；新算法先做一小时可行性探针；开项按 BACKLOG"EV 排序"（效果×通过概率÷时，tools/ev_rank.py 在开机钩子与 check 中核查，零新局探针未做的项不得为"现在"） | 因：HV2 未先测上限；飞轮第 1 圈未算 EV 就产数（2026-12-18） | 源：docs/decisions.md:1311、docs/decisions.md:801、docs/decisions.md:1553
- P17 [现行] 先小试并预测正式区间宽度，能出结论才正式跑；小试未过预写线即停，不调参重跑 | 因：RT 跑 632 局得"未定" | 源：docs/decisions.md:858、docs/decisions.md:1337
- P18 [现行] 加数据或算力前先用学习曲线算边际收益 | 因：HV3 超 500 局后每翻倍只 +0.01 | 源：docs/decisions.md:1324
- P19 [现行] 纯提速走等价通道（逐着逐值相同＋每秒节点），不占对局；进对局台前先报触发率与节点代价 | 因：无效候选曾占对局 | 源：docs/decisions.md:1207
- P78 [现行] 离线收益再扩量之前，先用 300 副端到端小筛确认能转成对局收益；端到端持平即停扩量 | 因：OL0c→OL0d 连续翻倍未验对局收益 | 源：archive/lab/prereg/ol0c-queue.json
- P79 [试行] 每个方向写累计预算（默认 3 次运行或 3 小时），到限无正证据自动封顶，重开须新证据；方向有 3 个"投入→收益"数据点后拟合饱和曲线报极限，极限低于所需效果（由目标倒推）即暂停；停滞＝连续 3 次未晋升比较或 12 个主动算力小时（不含空闲产数） | 因：方向可无限续命 | 源：docs/decisions.md:1337 | 复审：下一个方向到限时看是否误封
- P20 [现行] 持续模式（多时段）只在用户明确指示时使用；否则一律 P10 的 60 分钟 | 因：用户 2026-12-15 裁定 Q2（经分叉会话 84b0f4 转达） | 源：docs/decisions.md:1253

## 统计与门槛
- P21 [现行] 门槛跑前写死，看结果后不改；放行记"未达＋豁免＋理由" | 因：吞吐门曾被事后改写 | 源：docs/decisions.md:439、docs/decisions.md:1001
- P22 [现行] 预登记阈值是预算不是证据；票书数字须由原生代码打印 | 因：手算数字曾入票 | 源：docs/decisions.md:565
- P23 [现行] 任一臂不由它自己用的评估器判定，也不用它的标注训练它；与裁判一致率不作棋力证据 | 因：自我一致假象；裁判与 HV1 共用手写估值 | 源：docs/decisions.md:274、docs/decisions.md:292
- P24 [现行] 真值只作训练标签与事后诊断；对局与逐着裁决只用当时可见信息 | 因：红线 5、C20 | 源：AGENTS.md:9、docs/decisions.md:704
- P25 [现行] 独立单位是局（或布局族），按局自助法，不按行 | 因：同局行高度相关 | 源：docs/decisions.md:150、docs/decisions.md:758
- P26 [现行] 筛选用新牌号，不与训练、早停、旧筛选重叠；确认用划分 2 或新牌 | 因：划分 1 内布局族会重复 | 源：docs/decisions.md:1353
- P27 [现行] 400 局筛选在 ±1SE 内至多一次新牌确认后关闭，<−1SE 立即关并做机理探针；结果按经验贝叶斯收缩 | 因：筛选离散小于抽样噪声 | 源：docs/decisions.md:1337、docs/decisions.md:1338
- P28 [现行] 不对已看结果的运行追加样本，另做全新确认 | 因：追加会偏 | 源：docs/decisions.md:943
- P29 [现行] 跨零写跨零，未决写"不确定"；多格中单格 2.5σ 记线索不记结论 | 因：多重比较 | 源：docs/decisions.md:150、docs/decisions.md:1370
- P30 [现行] 测法先过哨兵（A/A、已知效应）；续局测法须有随机续局或同决策的次优着基线；每个探针须有已知效应的正对照臂，否则标"无正对照"且其阴性不得用于关闭方向 | 因：混沌使任一改着翻转 1/4–1/3 | 源：docs/decisions.md:1258、docs/decisions.md:1367
- P31 [现行] 截断局不作 0.5 标签，和局与截断分开报 | 因：C18 | 源：docs/decisions.md:675
- P32 [现行] 效果检查前先过出手率门（≥5% 决策改着且多数布局出现） | 因：稀有钩子白占对局 | 源：docs/decisions.md:926
- P33 [现行] 改决策核心的须整局配对验收；单点替换只作诊断 | 因：单次替换测出相反方向 | 源：docs/decisions.md:1020、docs/decisions.md:1114
- P34 [现行] 基线读代码确认：HV1 叶估值是 do1::evaluate，v1-gbdt 是 HV1 中 k=0 的旗危项 | 因：OL0 险些比错基线 | 源：tests/do1/search.h:45、tests/hv2/value.h

## 晋升与筛选
- P35 [现行] 对现冠军 ≥0.53 且与整体协同即可整体或部分替换；每代瞄准 ≥0.58，并对固定锚点复核 | 因：用户定 | 源：docs/decisions.md:1315、docs/decisions.md:1328
- P36 [现行] 有用门：经验贝叶斯收缩后 ≥0.53 或原始 ≥0.55，再新牌确认 | 因：HV4 预写 | 源：docs/decisions.md:1350
- P37 [现行] 序贯检验：快筛 GSPRT 0/+60、确认 0/+20，α=β=0.05，每模式 ≤200 副 | 因：Fishtest 方法；批准记录待查（Q3） | 源：docs/decisions.md:1159、docs/decisions.md:1303
- P38 [现行] 对局用用户布局库发牌（四布局＋先手、两队互换），自选布局另报 | 因：不用系统随机布局 | 源：docs/decisions.md:1122、docs/decisions.md:1329
- P39 [现行] 各模式各有冠军；对手、哨兵、训练数据用最新冠军；冻结 v3 只作退步锚点 | 因：旧算法留噪声 | 源：docs/decisions.md:1277
- P40 [现行] 下一改进目标从失误分布中选；诊断类票以交付物验收 | 因：凭代价低选方向曾无效 | 源：docs/decisions.md:938、docs/decisions.md:1252
- P41 [现行] 未晋升候选移出产品目录、留标签与回执；在役部件替代品上线后才退役；有更好方案可直接废旧票 | 因：用户授权 | 源：docs/decisions.md:390、docs/decisions.md:1323、docs/decisions.md:1248

## 票、分支与合并
- P42 [现行] 每票独立 codex/ 分支与工作树；用 merge_ticket.py --expect-main 合并，附首行 CHECK HEAD 的全量日志；check.ps1 在 pwsh 下跑 | 因：PS5 最后一步失败 | 源：docs/decisions.md:594、docs/decisions.md:1374
- P43 [现行] 未通过验收的分支不合并，保留作证据 | 因：ENGINEERING_RULES"整支丢弃"已过时 | 源：AGENTS.md:16、docs/decisions.md:264
- P44 [现行] 默认单票串行；授权时开 3–4 个 allowed 互斥的工作树；互相依赖的票一人做完 | 因：用户授权 | 源：docs/decisions.md:338、docs/decisions.md:1344
- P45 [现行] 工人或子代理第 0 步核对前提，不符即停留问题卡 | 因：抓主控错误的主力 | 源：docs/decisions.md:359、docs/decisions.md:801
- P46 [现行] 同票 2 个设计反例停补丁重写，第 3 个报用户；同一产物改第 3 次前送异构审计 | 因：连续补丁 | 源：docs/decisions.md:578、docs/decisions.md:587
- P47 [现行] 复盘写疏漏／不足／改进，同类第二次出现须落成机械检查，不扩写清单 | 因：22 条清单未阻止复发 | 源：docs/decisions.md:811、docs/decisions.md:586
- P48 [现行] tools 与产品代码增量须在票 JSON 声明 complexity_allowance 并 --accept | 因：复杂度棘轮 | 源：docs/COMPLEXITY_RULES.md、docs/decisions.md:389
- P49 [现行] 多步提交写成 set -euo pipefail 脚本；转义多的代码用文件编辑工具写 | 因：长命令中途失败误提交 | 源：docs/decisions.md:668、docs/decisions.md:816
- P50 [现行] main 上外来提交须主控审阅；一次性原型放 build/ 或 archive/lab，不进产品 | 因：904b2bf 审阅 | 源：docs/decisions.md:1051、docs/decisions.md:1112
- P51 [现行] 改默认值附全库调用方搜索；复用工具须读入口参数并给锚点 | 因：曾漏入口 | 源：docs/decisions.md:841、docs/decisions.md:891

## 代码、构建与检查
- P52 [现行] 规则核心唯一在 C++，Python 只聚合不复写规则 | 因：AGENTS | 源：AGENTS.md:19
- P53 [现行] 新功能为缺省关的开关；缺省输出与黄金日志逐字节不变 | 因：冻结门 | 源：docs/decisions.md:1001、docs/decisions.md:1057
- P54 [现行] 缺必需配置即拒绝启动，显式 none 才允许 | 因：缺省值曾造成错误数 | 源：docs/decisions.md:433、docs/decisions.md:528
- P55 [现行] 修复做"故意弄坏"验证；修过的缺陷变成 INV 性质测试 | 因：防回归 | 源：docs/decisions.md:676、docs/decisions.md:530
- P56 [现行] 隔离门：固定观察只换真值选着一致并有正对照；换叶或换信念前重跑 | 因：只有负例时"从不证"也能过 | 源：docs/decisions.md:725
- P57 [现行] 常数按依据分级，不新增说不出依据的手调常数 | 因：外部评审 | 源：docs/decisions.md:486
- P58 [现行] 下载安装记版本、来源、SHA-256，先在隔离目录审阅 | 因：红线 4 | 源：AGENTS.md:10、docs/decisions.md:336

## 数据、隐私与发布
- P59 [现行] 人谱、布局库与 data/ 只在本机，不提交、不上传，内容不进对话、日志与回执；人谱可本机预训练 | 因：红线 8 | 源：AGENTS.md:13、docs/decisions.md:1344
- P60 [现行] 学习只在本机；库布局、先验与模型不上云 | 因：用户定；与红线 4 的关系见 Q6 | 源：docs/decisions.md:1330
- P61 [现行] 发布为追加快照提交、不改写历史；推送前后跑 publish_check 与全历史扫描 | 因：PUB 流程 | 源：docs/decisions.md:1090、docs/PUBLISHING.md
- P62 [现行] 外部审计或商议只给过了 publish_check 的包，不给项目目录 | 因：防外泄 | 源：docs/decisions.md:637

## 协作与用户保留
- P63 [现行] 不派 Codex 工人；主控在本会话做，可用至多 3 个自己的子代理 | 因：用户 | 源：ops/forward.json
- P64 [现行] 流程事项经 Gemini 商议后主控裁定；包只给证据与选项不给倾向；记录采纳与不采纳理由 | 因：防锚定 | 源：docs/decisions.md:604、docs/decisions.md:606、docs/decisions.md:623
- P65 [现行] 用户保留：红线及解释、全局配置、发布推送、首次填充只读数据、第三方入 core、替换练习台现役棋手、返工第 3 轮、晋升规则与目标口径、课程顺序 | 因：商议不等于授权 | 源：docs/decisions.md:605、docs/decisions.md:1315、docs/decisions.md:953
- P66 [现行] 练习台产品改动开票前须用户同意；qq_shim 搁置不动 | 因：用户 | 源：docs/decisions.md:1322、docs/decisions.md:806

## 已淘汰（不要再用）
- P90 [淘汰] 把 CONTINUE 改成只放指针、改 progress 字段 | 因：改约定无证据 | 源：docs/decisions.md:364 | 换：保留由 forward.json 生成的 CONTINUE
- P91 [淘汰] 中断运行一律重跑／截到完整行补缺口 | 因：三种说法并存 | 源：docs/decisions.md:1295、docs/decisions.md:1336 | 换：P04
- P92 [淘汰] agent-autoloop 中台与 junqi-serial、serial_worker 串行派工 | 因：中台已收口 | 源：docs/decisions.md:331、docs/decisions.md:610 | 换：P63；ops/README.md 与 ops/serial.json 只作历史
- P93 [淘汰] 本机 8 小时算力上限 | 因：被一次运行 60 分钟取代 | 源：docs/decisions.md:763 | 换：P10
- P94 [淘汰] 联赛对手与 79/309 块面板对冻结 v3 晋升 | 因：v3 已退为锚点 | 源：docs/decisions.md:294、docs/decisions.md:304 | 换：P38、P39
- P95 [淘汰] 负结果候选作研究记录合并 | 因：产品目录变杂 | 源：docs/decisions.md:328 | 换：P41
- P96 [淘汰] 以脱敏单提交强推改写公开历史 | 因：用户选追加 | 源：docs/decisions.md:551 | 换：P61
- P97 [淘汰] tools/audit_run.py 审计 | 因：与 agent-cast 重复 | 源：docs/decisions.md:637 | 换：agent-cast
- P98 [淘汰] 真值不得定义训练目标 | 因：过宽 | 源：docs/decisions.md:201 | 换：P24
- P99 [淘汰] 全明结果不作晋升依据、只四暗对 v3 排名 | 因：课程分阶段 | 源：docs/decisions.md:166 | 换：P39

## 研究方向（数字为测得上限或结果）
- D01 [封顶] 隐藏模式加算力、加深加宽 | 因：开发筛选曾见约 +6（双明 55–57，四暗 51.5），新牌确认未复现（双明 0.515、0.475）；裁判处处 54.1/51.25 | 源：docs/decisions.md:1349、archive/lab/README.md | 重开：搜索结构改变（网络引导或 PUCT）
- D02 [关闭] 搜索改着类（J2 采样世界、SL、RT/RT2、VW、FG G3–G9、FGR0、FG2 循环 5） | 因：门未过或序贯检验拒绝 | 源：docs/decisions.md:483、docs/decisions.md:845、docs/decisions.md:1201、docs/decisions.md:1269 | 重开：健全的新证明方法或新证据
- D03 [封顶] 证明钩子（DP、FV/EG） | 因：已采纳但覆盖稀少 | 源：docs/decisions.md:925、docs/decisions.md:975 | 重开：HV 底座上覆盖 ≥0.5% 局
- D04 [封顶] 转化修正（领先未赢局换裁判着） | 因：定向只多 +5–7pp，整体约 +1 分 | 源：docs/decisions.md:1358 | 重开：无
- D05 [关闭] 手写估值调参与新特征（C02、SA、G7 Texel、旗壳、团队协同） | 因：未过门或变差 | 源：docs/decisions.md:1040、docs/decisions.md:1237 | 重开：可定位的单项贡献
- D06 [关闭] 学得叶项与双明结局价值（HV2 失旗项、OL0 结局网与身份头、OL0b 残差） | 因：HV2 H0；OL0 未过 2% 门，身份头不胜已有信念行；双明学习曲线在手写水平持平 | 源：docs/decisions.md:1308、docs/decisions.md:1380、docs/decisions.md:1381 | 重开：信念接近真值，或新标签源
- D07 [封顶] 叶估值层整体余量 | 因：真身份下 96–98%，余量在信念 | 源：docs/decisions.md:1309 | 重开：信念接近真值后
- D08 [封顶] HV3 根信念修正（四暗冠军 +52.5 Elo） | 因：数据每翻倍约 0.01，近被动上限 | 源：docs/decisions.md:1316、docs/decisions.md:1324 | 重开：能用更多独立标签的模型
- D09 [关闭] 其他信念路线（K1、BD1、BD2/3、BL2、特征族、温度） | 因：平均更准但决策点不更好 | 源：docs/decisions.md:382、docs/decisions.md:1262 | 重开：以决策点准确度为目标重训
- D10 [封顶] 每着都用的信念质量与整局一致性（暂停） | 因：D3 真值单着 +0.02–0.03 按着累加；c6h 分层后杠杆在敌方＋搭档联合，学得模型只拿到很小一部分 | 源：docs/decisions.md、archive/reports/c6h.md | 重开：信念模型对数损失改善 ≥0.03 nat（按 HV3 换算约 +3 分）的新方法
- D11 [封顶] 按队联合信念（四暗，暂停） | 因：联合揭示超加 +0.033（CI 0.004–0.063）；原型离线 −1.1%（约 +1.9 分，低于晋升线），200 对 0.4875 | 源：archive/reports/c6h.md | 重开：同 D10
- D12 [关闭] 主动信息、隐蔽与诈唬（信息项、CONCEAL_K、反读者、BLUFF_EPS） | 因：四种根选择机制都失败 | 源：docs/decisions.md:1317、archive/lab/README.md | 重开：不牺牲着法质量的机制（布阵层或学得混合策略）
- D13 [封顶] 隐蔽上限（对手对我失明 62%/67%） | 因：有余量但机制未确认 | 源：archive/lab/README.md | 重开：同 D12
- D14 [封顶] 四暗结局价值／OL1（暂停） | 因：叶子离线 −0.061%（CI ±2%）；OL0d 集成 −3.5% 未落到叶子 | 源：archive/reports/c6h.md、docs/decisions.md | 重开：同分布叶子标签降噪（非终局标签）或 HV3 自对弈训练数据
- D15 [关闭] 应手预测（附加应手模型、GBDT 排序器、公共应答网、对手视角搜索） | 因：都未超应答律 top-2 44–45% | 源：archive/lab/HANDOVER-2026-12-15.md、docs/decisions.md:1334 | 重开：top-2 明显高于 45% 的预测器
- D16 [封顶] 完美应手上限 59%（+9） | 因：依赖对手私有知识 | 源：archive/lab/HANDOVER-2026-12-15.md | 重开：同 D15
- D17 [封顶] 模仿或蒸馏裁判、第 0 代网络排序 | 因：裁判对 HV1 +4/+1；有用门未过 | 源：docs/decisions.md:1349、docs/decisions.md:1359 | 重开：明显更强的裁判或新标签源
- D18 [关闭] 早期学生、课程、蒸馏 v3、DMC 学习系统 | 因：未稳定超过 v3 | 源：docs/decisions.md:328、docs/PLAN_LEARNING_SYSTEM.md | 重开：无
- D19 [开放] 人谱策略预训练（只在本机） | 因：已备严格重放样本，未测 | 源：docs/decisions.md:1344
- D20 [待用户] 训练期带真值、逐步撤去的引导训练（Suphx 式） | 因：列为待裁定未见裁定 | 源：docs/PLAN_EFFICIENCY.md:50
- D21 [封顶] 教练层（仅早中局；集火、撤守、翻盘、护搭档四意图按局面选择） | 因：C0 余量 −0.022／决策（CI −0.065…+0.022），但采样缺陷只覆盖每局前 9–43%（c0_tools 按 4 字节算着法，实为 2；101 局误排除）；正对照 +0.33 | 源：docs/decisions.md、build/c0/sample_audit.py | 重开：修正后的后半局重采样（Codex b7 长跑之后，按预期效果排队）
- D22 [封顶] DO2 搭档机会节点 | 因：两层深度下 1/200 根改着 | 源：docs/decisions.md:1283 | 重开：搜索更深时
- D23 [开放] 布阵优化（只换布局、同棋手配对）与自选布局协议 | 因：B5-0 四暗 HV5 自选布局对库发牌确认 0.671（450 副，2026-12-17），用户晋升为 HV7、自选布局入协议；双明 B5-DO 进行中 | 源：docs/decisions.md:1131、docs/decisions.md:1329
- D24 [开放] 不可预测性与可被利用度 | 因：现有棋手全部确定性，未测 | 源：docs/PLAN_STRENGTH_NEXT.md
- D25 [封顶] 全明提速换 Elo（每倍节点 +80～110 后递减） | 因：隐藏模式算力换 Elo 平 | 源：docs/decisions.md:1201、docs/decisions.md:1227 | 重开：隐藏模式搜索结构改变
- D26 [关闭] 其他提速（跨步置换表、编译器标志、消除网络计算） | 因：命中 0.25%、0%、1.014 倍 | 源：docs/decisions.md:1286、archive/lab/README.md | 重开：无

## 待裁定（裁定后改上面对应行并删去本条）
- Q3 晋升测法改两级固定样本（初筛 300 副、120 副无望止损；复核 600 副新牌、300/450/600 三次看）并加锚点、时间比 ≤1.2（预期或实测收益大时可破例筛选或晋升，用户终裁，2026-12-17）；预注册门须先核算可行性（2026-12-18）、冠军锁；双轨：研发冠军自动、练习台须批（用户）
- Q5 红线 8 的 Gemini 全权限例外（docs/decisions.md:622）未写进 AGENTS（用户）
- Q6 红线 4 允许自对弈上云，但 P60 不许库布局上云，现有自对弈实际不能上云；影响云端算力计划（用户）
- Q7 strategy/ 禁 if(all_open) 分支（docs/decisions.md:168）与全明专用冠军 V5（docs/decisions.md:1139）冲突，未撤销（主控）
- Q9 过时文件：ops/serial.json、ENGINEERING_RULES §7 及缺失引用、PLAN_* 多份、BACKLOG §0–4（主控标注"历史"或归档；ops/README.md 已标历史）

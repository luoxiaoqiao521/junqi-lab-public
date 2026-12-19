# 重启续作（2026-12-17 关机存档，主控 97d19a）

1. 读 AGENTS.md、ops/LEAD.md、docs/BACKLOG.md 顶部"现在"行；ListAgents 确认无其他主干会话，新会话接任主干并更新 ops/LEAD.md。
2. 关机时两名子代理被中断，它们的工作树仍在（git worktree list，带 locked 标记属正常）：
   - B5-DO（双明自选布局对 HV6）：D:/junqi-lab/.claude/worktrees/agent-a8291947b90228454，分支 claude/b5do。
     读 tests/b5do/LEDGER.md 与 prereg.json；牌号：j2 划分 0 30000–39999（HV6 自对弈），筛选 划分 1 16500–16949，确认 划分 2 8500–8949，锚 对 HV1 划分 1 15250–15399。
   - C1w（直接胜负叶项替换 HV2 失旗项，可叠 JB）：D:/junqi-lab/.claude/worktrees/agent-a210d9d6e796df553，分支 claude/c1w。
     读 tests/c1w/LEDGER.md 与 prereg.json；牌号：开发 划分 1 17400–17599，筛选 16950–17399，确认 划分 2 9000–9449。
     修订：时间比超 1.20 而预期收益大时不自动去 JB，报两种时间比交用户（用户裁定 2026-12-17）。
   续作方式：给每项开新子代理，指向原工作树、COMMON 规则（archive/lab/round-1217/COMMON.md）与其 LEDGER；被中断的运行在 LEDGER 里标"中断"，用同一牌号段重跑（未出结果，不算看过数据）；已出结果的段不重用。
3. 合并前查分支只改自己的 tests/<id>/（git diff --name-only main...claude/<id>），--no-ff 合并，结果写 docs/decisions.md、ops/ladder.jsonl（与冠军比过的候选）、ops/deals.json used。
4. 冠军：四暗 HV7（archive/lab/hv7/final.json；本机副本 data/derived/hv7/），双明 HV6（archive/lab/hv6/final.json）。四暗候选对 HV7；不改布局的候选双方同用选布器；库发牌对 HV5 的筛选作同差比较，过了再在选布器下对 HV7 确认。
5. 晋升由用户裁定；大突破可为时间比等限制破例（用户终裁）。

## 关机时两项的确切位置（子代理回执，2026-12-17）
- B5-DO（提交 4f11eb51）：复现 32/32、选布器移植已知答案测通过、g3 表 2,000 局；HV6 自对弈约 6,800 局／时。self-1（划分 0 30064–32043）被中断、无数据，原段重跑；再跑 self-2、self-3（共 30000–35999，6,000 局），建 j2 表、拟合选布器；交叉拟合增益 <0.03 即停。步骤见 tests/b5do/LEDGER.md 末尾六步。
- C1w（提交 f54454f8）：离线门 +1.812%（对 v1，SE 0.216）过；C++ 逐行一致；关项时对齐 HV5；隔离 48/48；改着 45.0%（分布条件 127<150 未过，已记录后推进）；时间比 C1w 单独 1.166、C1w＋JB 1.307。预期 C1w 单独 +4.3 分、叠 JB +5.9 分。下一步：C1w 单独筛选第 1 波（划分 1 16950 起 150 副）按预注册续波；命令见 tests/c1w/LEDGER.md 末尾。
- 待问用户：C1w＋JB 时间比 1.307 超 1.20、预期 +5.9 分，是否按破例条款筛选。

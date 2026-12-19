# 串行续跑现役入口

Main 7db8430efde1b08602eacc92ef91ca09cc383e19

Champions (2026-12-18): HV11 four-dark (archive/lab/hv11/final.json = HV8 + PAC-MP principle filter), HV10 double-open (archive/lab/hv10/final.json). Work order: docs/BACKLOG.md section EV 排序 (python tools/ev_rank.py).

做法与方向登记 [ops/PRACTICES.md](PRACTICES.md)：现行 68 · 试行 5 · 淘汰 10 · 开放 3 · 封顶 14 · 关闭 8 · 待用户 1

当前票 [hv4-expert-iteration](../docs/TICKET_HV4.md)

## 下一步

- Restart: read the top of docs/BACKLOG.md (现在 line, EV 排序 table, 提议), then python tools/runq.py status and ops/LEAD.md; update 现在 before each next step.
- Next items come only from the EV table (LR1 -> DR1 -> K1 -> N7 -> N6 -> R10 -> N14); cpu_lock needs JUNQI_EV_ROW; review asks the four questions in docs/REPORTS/retro-1218-root-causes.md.
- Standing default (user 2026-12-18): items awaiting user review go ahead with the controller recommendation, user may revoke. D1 = root-gated probe PD1; JB = step 1 only if P11 passes (build/consult/d1-jb-1218/ruling.md).

## 现行授权

- Local four-dark review, training and self-play only; red lines in AGENTS.md.
- Gemini audits (full permissions, user exception) and decision consultation (agent-cast, member antigravity-full, on scrubbed packets); user-reserved decisions per docs/TASK_AMENDMENTS.md.
- Merges via tools/merge_ticket.py; heavy compute via tools/runq.py queues (cpu_lock inside, 32 threads per wave); Codex workers not dispatched (user); up to 3 own subagents.

## 暂停

- tools/qq_shim (QQ client DLL injection): set aside by the user; do not run, commit or delete.

<!-- junqi-next: hv4-expert-iteration -->

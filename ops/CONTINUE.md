# 串行续跑现役入口

Main 3530dea4ef7824fc35838d774a2d0e68c171bc5b

Playable version 1 (T1 + C3, ladder levels 1-2) is the practice engine; next goal is a stronger player than v3 on unseen layout families.

当前票 [publish-update-2](../docs/TICKET_PUB2.md)

## 下一步

- Finish and merge CA (constant audit): replace rank-agnostic scoring constants only with A/B evidence.
- Controller rewrites V2 (reply-aware choice) per constraint C11; step 0 checks whether J2 search can host it; Gemini audits the design before code.
- ENT stage 2 after CA: wire context caps, ticket lint and constraints into agent_lint and check.

## 现行授权

- Local four-dark review, training and self-play only; red lines in AGENTS.md.
- Gemini read-only audits and decision consultation (tools/audit_run.py); user-reserved decisions per docs/TASK_AMENDMENTS.md.
- Merges via tools/merge_ticket.py; heavy compute via tools/cpu_lock.py, jobs over 20 minutes split into run_job blocks.

## 暂停

- F1c (resume at block 14)
- R2b (premise under review)
- BL-2 (after CA)

<!-- junqi-next: publish-update-2 -->

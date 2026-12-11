# 串行续跑现役入口

Main 84606b967cae1a902a499b9eac82ea17d7afcb1d

Practice engine: v3-native-proof (four-dark). Curriculum stage 1 (four-player full visibility) now uses the v3 port as its decision core (VF).

当前票 [ib2-first-response](../docs/TICKET_IB2.md)

## 下一步

- IB2: move the confirmed first-response intruder-bomb rule into the product (default off), synced against EV records.
- Then: controller diagnoses the next stage-1 candidate on EV (search with quiescence on the v3 evaluation is the leading idea); only a checked mechanism becomes a ticket.
- V0 cheap checks; PLAN_BELIEF_AND_AUDIT revision; belief grafting in stage 3.

## 现行授权

- Local four-dark review, training and self-play only; red lines in AGENTS.md.
- Gemini audits (full permissions, user exception) and decision consultation (agent-cast, member antigravity-full, on scrubbed packets); user-reserved decisions per docs/TASK_AMENDMENTS.md.
- Merges via tools/merge_ticket.py; heavy compute via tools/cpu_lock.py, jobs over 20 minutes split into run_job blocks.

## 暂停

- F1c (resume at block 14)
- R2b (premise under review)
- BL-2 (after CA)
- tools/qq_shim (QQ client DLL injection): set aside by the user; do not run, commit or delete.

<!-- junqi-next: ib2-first-response -->

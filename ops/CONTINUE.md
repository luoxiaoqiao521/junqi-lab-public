# 串行续跑现役入口

Main dbb86ae417b65cf0f67cafb9861e1cbc1d918f27

Practice engine: v3-native-proof (four-dark, proof budget 250k kept). Stage 1: product V5 ported speed-ups at 320k nodes (beats old 20k; puzzles 0/35 -> 29/35); hand-made full-visibility changes at a bottleneck. Stage 2: double-open D1 beats the practice engine (~88-91%); oracle ceiling 92.4% (beliefs are the bottleneck).

当前票 [hv4-expert-iteration](../docs/TICKET_HV4.md)

## 下一步

- HV4 expert iteration: gate 0 (public reply network, offline), label/encoding v2 with same-depth targets, generation-0 network, both isolation tests, then network-guided search screens against the champions (HV1 double-open, HV3 four-dark).
- Process: 400-game screens on fresh dev indices, one pre-registered held-out GSPRT per candidate (pre-registration committed before the run), anti-drift tripwires once the loop is automatic.
- Lab record of closed directions and tools: archive/lab/README.md.

## 现行授权

- Local four-dark review, training and self-play only; red lines in AGENTS.md.
- Gemini audits (full permissions, user exception) and decision consultation (agent-cast, member antigravity-full, on scrubbed packets); user-reserved decisions per docs/TASK_AMENDMENTS.md.
- Merges via tools/merge_ticket.py; heavy compute via tools/cpu_lock.py, jobs over 20 minutes split into run_job blocks.

## 暂停

- tools/qq_shim (QQ client DLL injection): set aside by the user; do not run, commit or delete.

<!-- junqi-next: hv4-expert-iteration -->

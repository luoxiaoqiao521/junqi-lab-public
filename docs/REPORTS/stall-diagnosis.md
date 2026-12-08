# Stall diagnosis receipt
Baseline: fe1a02ea94a186e00acbaa8dae170868ad707075. Branch: codex/stall-diagnosis.
Only diagnostic tooling and task/report state changed. No product scoring/rules/default/golden files changed; nothing deleted.

96 games, frozen seeds 1000..1031, random / heuristic-ns / heuristic-ew, each core-replayed. Descriptive reuse of existing validation seeds, not independent strength evidence.
Random: 16/32 draws, combat 8.70%, immediate same-seat reversed edge 3.07%, previously used directed edge 15.90%.
H-NS: 32/32 draws, combat 12.50%, reverse 15.98%, repeated 24.11%.
H-EW: 32/32 draws, combat 13.62%, reverse 13.51%, repeated 21.53%.
All 64 heuristic draws end at no_progress=70. This matches the configured 70-ply collision-free draw rule. Combat is not globally lower. Elevated reversals support local oscillation after engagements, not a proven causal attribution to any single score term.
Per-game quiet destination node counts are in stall-diagnosis.json. They are destination frequency, not proof of immobility or persistent piece identity. Aggregate rates include both teams and are weighted by plies.
Code evidence: heuristic has no history; distance/camp terms reward local improvement, unknown-target exposure depends on own rank, HQ entry receives -80 unless flag publicly known. These are candidate mechanisms; no counterfactual intervention yet. Next ticket: inspect terminal 70-ply windows and rank legal alternatives using only contemporaneous Observation, by strategy seat; freeze separate development seeds before changing scoring. Do not tune against the reused frozen evaluation set.

Autoloop run 3: claimed and started, but timed out after 2 minutes without successful read/execute receipt. Stopped, rule paused, no active/queued jobs; old M1 remains paused. Evidence stall-smoke.txt. No Claude/auth/network changes. Frontend only writer after stop.
Validation attempts: initial shell policy failure; process-local Bypass then linker file-lock failure because diagnostic executable was active; rerun after diagnostic exit. Full output stall-check.txt. These failures are retained.
Unverified: peak memory, independent review, browser visuals, QQ rule compatibility, real-room observations. User now permits read-only room evidence collection; none collected this ticket. No online advice/actions.

Final check.ps1 exit 0; diagnostic script exit 0 (96 simulations + 96 core replays). Diff review: no product changes; no truth/views access in diagnostic. Independent review pending.
14B2045332FF30D1437A323CD7288F37CEB68319F9CDC7043112A75EDBEA4D59 D:\junqi-lab\docs\REPORTS\stall-check.txt
9CB1FF7B75CAAF91E9A788AE39FD117AA89192821016F63454FF9A2A4B6A8B41 D:\junqi-lab\docs\REPORTS\stall-diagnosis.json
482B1A4602BD7103B1B39D7175500C6C57126898BEA0DBE0171501C1E8E601B5 D:\junqi-lab\docs\REPORTS\stall-smoke.txt

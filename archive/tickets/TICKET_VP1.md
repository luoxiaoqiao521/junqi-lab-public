# Ticket VP1 `vp1-v5-speed-budget`: port the forge's identical-play speed-ups into product V5, raise its budget within move-time limits, and offer it as the full-visibility practice opponent (brief format 2)

Curriculum: stage 1 (full visibility) product, plus a practice-engine measurement for four-dark. FGR0 showed that short-range defence improves strongly with depth: at 20k nodes the champion solves 0 of 30 sealed defence puzzles, at 100k nodes 26 of 35 development puzzles; node doubling measured +107.5 Elo (10k->20k) and +50.4 (20k->40k). The user approved giving the production V5 and the practice opponent a larger budget wherever move time allows. Product V5 (`sim/v5_search.h`) still lacks the forge speed-ups that play identically (G2 reverse flag-threat scan, 2.19x; the bundle of zero-allocation move generation, capture-only generation and leaf table, 1.25x; together `v51pack`).

## 依据

- 原生打印 every caller of the V5 configuration file (调用方 search): `build/dispatch/vp1-callers.txt`.
- The product budget is one setting「"nodes": 20000,」：`config/v5-search.json:14`, parsed with an upper bound「c.max_depth=number("max_depth",1,63); c.nodes=number("nodes",1,20000000);」：`sim/v5_search.h:39`.
- The forge champion is a fixed set of identical-play changes「if (name=="v51pack" || name=="v52pack") return G2|G1|TakeOnly|LeafTable|(name=="v52pack" ? G6 : 0);」：`tests/forge/variants.h:17`; 原生打印 their implementation and equivalence evidence: `tests/forge/search.h`, `archive/reports/fg-forge.md` CONTROLLER_PROVISIONED.
- 原生打印 FGR0's depth evidence: `archive/reports/fgr0-flag-loss-study.md` CONTROLLER_PROVISIONED.
- The practice launcher's policy list (no V5 option today)「'heuristic-3-ns','heuristic-3-ew','heuristic-3-all','heuristic-3-south','heuristic-3-east')][string]$Policy='random',」：`start-mvp.ps1:4`.

## 待测

- Move time of the ported product V5 per budget (20k, 40k, 60k, 100k, 160k nodes) on 200 library positions, single process, under the CPU lock: median and P99 milliseconds. The chosen budget is the largest whose median is at most 400 ms and P99 at most 1,500 ms on this machine; report the table.
- Whether the four-dark practice engine (v3 with the proof hook) gets stronger with a larger proof budget: step 0 finds its budget parameters in code and reports them before any change.

## 设计选择

- Port G2, G1, capture-only generation and the leaf table into `sim/v5_search.h` exactly as in the forge; equivalence first: at the old budget, the ported V5 must give identical moves and identical node counts to the current product V5 on 200 roots and in 20 replayed games (G2 changes how the threat term is computed, not its value; the forge verified 3,668,883 identical leaf values).
- Budget: set `nodes` to the chosen value from 待测; record the time table in the receipt.
- Strength check (not a gate on the port, which is pure speed): new-budget V5 versus old 20k V5, full visibility, library deals, teams swapped, `SEQUENTIAL: elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=150`; plus the 35 development puzzles at both budgets.
- Practice opponent: add a `v5` policy to the practice launcher for the full-visibility mode (both seats of the opponent team use V5 at the product budget); other modes refuse it with a clear message.
- Four-dark practice engine: if a proof-budget parameter exists, screen a larger proof budget against the current one in four-dark (same SEQUENTIAL line, cap 100); adopt it only on accept, and only if its median move time stays at most 400 ms.

## 小规模试验

- Unit (尺度): game score per deal in Elo; milliseconds per move. δ = +60 Elo. "明确" = a boundary within the cap. The time table of 待测 is the pilot; 预测 the strength gain from the doubling curve; 停票 after the pilot only if no budget above 20k meets the time limits.

## 约束

- C14: V5 keeps its leaf evaluation and capture extension. C15: V5 stays full-visibility only and refuses other modes.
- Golden log, C1 audit and frozen gates byte-identical (V5 remains off in every default game); update only V5-specific expectations that pin the budget, with old and new values in the receipt.
- No change to `core/` or rules; do not touch `tests/forge` (a parallel forge ticket) or `tests/bl10`.

## 做什么

0. Time table per budget; locate the practice engine's proof budget; report once.
1. Port and equivalence; choose and set the budget.
2. Strength check and puzzle comparison; practice-launcher `v5` option; four-dark proof-budget screen if applicable.
3. Format R receipt.

## 验收（预登记）

1. Equivalence at the old budget: identical moves and node counts on 200 roots and 20 games.
2. The time table and the chosen budget are reported; the strength check reaches a boundary or reports undecided.
3. Golden log and C1 unchanged; ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: both opponent seats use V5 in the practice option; eliminations by the rules core. Collisions and flags: unchanged rules; the threat term's value is identical after the port. Caches: the leaf table is per search, as in the forge.

## 门的盲区

- The equivalence check catches any behaviour change from the port; the strength check measures only against old V5, not against human players.

## 范围

`sim/v5_search.h`, `config/v5-search.json`, `start-mvp.ps1`, `tests/vp1`, `tests/verify/vp1-v5-speed-budget.py`, `tests/verify/v5-search.py`, `docs/TICKET_VP1.md`, `docs/REPORTS/vp1-v5-speed-budget.md`, `ops/tasks/vp1-v5-speed-budget.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`.

## 裁定（主控 2026-12-13）

1. Four-dark practice proof budget: approved as proposed. Screen in tests/vp1 only, with explicit Limits{5,500000,0ms} versus the current 250000, four-dark, library deals, teams swapped, SEQUENTIAL elo0=0 elo1=60 alpha=0.05 beta=0.05 unit=deal cap=100; also report median and P99 move time. Do not change config/dp-practice.json, sim/dark_proof.h or tests/verify/pd-practice-proof.py; adoption is a separate controller decision.
2. Scope: add tests/cs1/probe.cpp; pin that historical probe explicitly to 20,000 nodes so CS1's acceptance and frozen results stay valid; show it still reproduces.
3. Data: the forge archives (data/derived/forge including rv2-hour1..4 and the 200-root bank) and build/arena/runs/final-v5-v3.jsonl are now copied into your worktree (read-only use). Use them there; do not reference the main worktree.  `CONTROLLER_PROVISIONED`
4. Practice option: approved. Source and local dist resolve config/v5-search.json and the layout library read-only from the repository root; a standalone package without them refuses with a clear message (the private layout library must never be packaged). --v5-team1 drives the east and west seats; north and south keep their current policy; no default changes.
Yes: once the time table meets the limits (median <= 400 ms, P99 <= 1,500 ms), proceed directly to the whole-game strength check as the ticket specifies, then the Format R receipt.

Controller ruling: approved. Add tests/verify/cs1-core-step-speed.py to 'allowed' and append this approval under the VP1 rulings heading. Change only the start-up assertion on the product budget (config['nodes']==20000) to a validity check of the allowed range; keep the layout hash check, the probe's explicit 20k pin, the per-root nodes==20000 checks, and the identical panel and two-arm results exactly as the original acceptance. Show that the CS1 verification still passes after your change and after the budget is raised.

Controller reply: time table accepted; equivalence at 20k accepted (200/200 identical). Since 160k still sits well inside the limits (median 128 ms, P99 273 ms), also measure 320k on the same 200 roots; choose the largest budget of 20k..320k whose median is at most 400 ms and P99 at most 1,500 ms, and report both rows. Then continue as planned: whole-game equivalence, the strength check of the chosen budget against old 20k V5 (with the 35 development puzzles at both budgets), the practice option, and the four-dark 500k proof-budget screen.

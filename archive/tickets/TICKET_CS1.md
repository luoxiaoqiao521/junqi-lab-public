# Ticket CS1 `cs1-core-step-speed`: speed up the core move function without changing any behaviour (brief format 2)

Curriculum: all stages (rules core performance). Forge cycle 3 profiled the full-visibility champion: the core `step` function takes 59.31% of search time, capture generation 16.48%, leaf evaluation 12.70%. Search depth is about 2.8 plies at 20k nodes, and node doublings still pay (+107.5 Elo for 10k->20k, +50.4 for 20k->40k). The forge cannot replace `step` (there is one rules core), so this ticket optimises the core itself. Behaviour must stay byte-identical. A second opinion (Gemini) ranked this the highest-confidence next gain; the controller found one concrete waste in the code.

## 依据

- 原生打印 the forge profile and curve (champion v51pack): `build/dispatch/cs1-forge-facts.md`.
- After every move the core finds the next seat to move「bool advance_turn(State& st, const Rules& rules, StepInfo& info) {」：`core/state.cpp:94`, by generating that seat's complete move list into a vector just to test whether it is empty「gen_moves(StateView{st}, s, buf);」：`core/state.cpp:101`.
- `step` checks whether a team has lost several times per move「const bool next_ready=!team_lost(st, 0) && !team_lost(st, 1) && advance_turn(st, rules, info);」：`core/state.cpp:168`; the check scans the board「bool team_lost(const State& st, int team) {」：`core/state.cpp:38`.
- The frozen reference log is produced by the core and must not change「ROOT / 'build/junqi.exe', 'simulate', '42', log, ROOT / 'config/ruleset.json',」：`tools/frozen_gates.py:32`.

## 待测

- The real share of `advance_turn` and `team_lost` inside `step`: step 0 profiles 200 positions with the product V5 search (`sim/v5_search.h`) at 20k nodes before any change; if together they are under 20% of `step`, report the actual hotspots and propose the change before implementing.
- Allocation count per `step` before and after (count, not wall clock).

## 设计选择

- Replace the emptiness test in `advance_turn` with an early-exit "does this seat have any legal move" function (no allocation; returns at the first legal move found), implemented next to `gen_moves` and sharing its legality rules (no second rule implementation: both must call the same per-piece movement helpers).
- Compute `team_lost` once per call site where the state has not changed in between; no caching across states.
- Other hotspots only if step 0 shows them and the same byte-identity holds.
- Equivalence evidence, in order of strength: all frozen gates byte-identical (golden seed-42 log, C1 240-game audit, every `tests/verify` gate that the full check runs); 200,000 random reachable states (from library-deal self-play prefixes) where old and new `step` produce identical State bytes and StepInfo; the product V5 search returns identical moves and node counts on 200 positions.
- Speed report: nodes per second of the product V5 search on the same 200 positions, before and after (median of 5 runs, same machine, under the CPU lock).

## 约束

- One rules core: no rule logic outside `core/`; the new function must share the existing movement helpers so legality cannot diverge.
- Red line 6: no rule value changes; pending rules stay pending.
- Golden log, C1 audit and all frozen gates byte-identical.
- Do not touch the forge (`tests/forge`, `config/forge.json`) or the belief ticket (`tests/bd2`).

## 做什么

0. Profile (待测); report the shares and the plan once.
1. Implement the early-exit check and the `team_lost` de-duplication.
2. Equivalence: frozen gates, 200,000-state differential test, V5 identical moves and node counts.
3. Speed report.

## 验收（预登记）

1. Every frozen gate byte-identical; the differential test finds zero differences; V5 moves and node counts identical on 200 positions.
2. Nodes per second of the V5 search reported before and after (no threshold; a speed-up below 5% is reported as "no material gain" and the change still merges only if it simplifies code).
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: turn order, skipped seats and eliminations must be identical (covered by the differential test, including seats with no legal move and exhausted-mover rules). Collisions and flags: unchanged code paths. Caches: none added across states.

## 门的盲区

- The differential test catches any behaviour change on reachable states; it cannot catch differences on states no self-play prefix reaches (frozen gates and archive replays cover other regions).

## 范围

`core/state.cpp`, `core/moves.h`, `tests/cs1`, `tests/verify/cs1-core-step-speed.py`, `docs/TICKET_CS1.md`, `docs/REPORTS/cs1-core-step-speed.md`, `ops/tasks/cs1-core-step-speed.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`.

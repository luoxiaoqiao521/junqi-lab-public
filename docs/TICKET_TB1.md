# Ticket TB1 `tb1-tenth-time`: the strength of the 320k-node V5 at one tenth of its time (brief format 2)

Curriculum: stage 1 (full visibility) product efficiency; the techniques carry over to the hidden-mode searches. VP1 ported the forge's identical-play speed-ups into product V5 and raised its budget to 320k nodes (median 227 ms, P99 545 ms per move); against the old 20k V5 it accepted at deal 19, and development defence puzzles went from 0/35 to 29/35. The user asked next for a method that reaches this strength in about one tenth of the time, then a test of whether further iteration has room.

## 依据

- 原生打印 the VP1 receipt (time table, strength check, puzzles): `archive/reports/vp1-v5-speed-budget.md` CONTROLLER_PROVISIONED.
- 原生打印 product V5 and its configuration: `sim/v5_search.h`, `config/v5-search.json`.
- 原生打印 FGR0's puzzle sets (35 development; 30 sealed, opened once in FG2): `tests/fgr0/RESULTS.md`, `data/derived/fgr0/` CONTROLLER_PROVISIONED.
- 原生打印 the CS1 differential harness for identical-behaviour checks: `tests/cs1`.

## 待测

- Share of moves that are "critical" under each candidate detector (flag threat within two moves, pending collision with a large piece, own flag guard under attack), measured on 200 library positions and on the champion's lost games; and how many of FGR0's development puzzles fall in the critical set.
- Hit rate of a search table kept between moves (fraction of nodes answered from the previous move's table) on 20 games.

## 设计选择

- Levers, each measured alone and then combined: (1) adaptive budget — a cheap critical-position detector gives critical moves the full 320k and other moves a small budget, with a fixed total per game so results stay deterministic; (2) keep the search table between moves (entries remain valid because positions carry their ply; deterministic given the game); (3) further identical-play speed-ups of capture generation and leaf evaluation, verified with the CS1 harness (identical moves and node counts).
- Target: average time per move at most 10% of fixed-320k's (about 23 ms on this machine) with strength not worse than fixed-320k: non-inferiority test `SEQUENTIAL: elo0=-30 elo1=0 alpha=0.05 beta=0.05 unit=deal cap=200` (accepting H1 means not more than 30 Elo worse), and development puzzles solved at least 27/35.
- Headroom check: extend the doubling curve of fixed budgets to 640k (S stage 0/+60, cap 150 deals per doubling) to see whether depth still pays beyond 320k.

## 小规模试验

- Unit (尺度): game score per deal in Elo; milliseconds per move; puzzle counts. δ = 30 Elo non-inferiority margin. "明确" = a boundary within the cap. Pilot: the two 待测 measurements plus lever (2) alone; 预测 the achievable time ratio; 停票 and report after the pilot if no combination can plausibly reach 10%.

## 约束

- C14: the search keeps leaf evaluation and capture extension. C15: full visibility only.
- Golden log, C1 audit and frozen gates unchanged (V5 remains off in default games); determinism: the same game and seed give the same moves.
- Changes that alter play (levers 1 and 2) go into product V5 only behind configuration switches, off unless this ticket's tests accept them; lever 3 must be byte-identical.
- No change to `core/` or rules; do not touch `tests/do2` or `tests/bl2`.

## 做什么

0. Critical-share and table-hit measurements; report once.
1. Lever (2) pilot; stop and report.
2. After the controller's go: levers (1) and (3), the combination, the non-inferiority test and puzzles; the headroom doubling to 640k.

## 验收（预登记）

1. Lever (3) identical in moves and nodes; levers (1) and (2) deterministic.
2. The combination's time ratio and non-inferiority verdict reported with puzzles; the headroom doubling reported.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: unchanged; both seats of a team use the same model. Collisions and flags: the critical detector reads collisions and flag threats from the board under full visibility. Caches: the table kept between moves is the only new cross-move state and is part of the determinism check.

## 门的盲区

- Non-inferiority against fixed-320k cannot show that the cheaper search is equally good against other opponents; puzzles cover only short-range defence.

## 范围

`sim/v5_search.h`, `config/v5-search.json`, `tests/tb1`, `tests/verify/tb1-tenth-time.py`, `tests/verify/v5-search.py`, `docs/TICKET_TB1.md`, `docs/REPORTS/tb1-tenth-time.md`, `ops/tasks/tb1-tenth-time.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`, blocks of at most 20 minutes.

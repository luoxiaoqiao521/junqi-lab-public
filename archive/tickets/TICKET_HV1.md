# Ticket HV1 `hv1-hidden-arch`: record the HV1 hidden-mode players as the frozen champions of double-open and four-dark (brief format 2)

Curriculum: stage 2 (double-open) and stage 3 (four-dark). HV1 was built in one 3-hour run by Codex (gpt-6.3-astra, persistent) from a lean prompt given by the user on 2026-12-14: build a step-change player for both hidden modes, judged head to head against the champions D1+B and DO2. The run worked only under `tests/hv1/`, `data/derived/hv1/` and `docs/REPORTS/hv1.md`, froze its players at 03:21 UTC (`tests/hv1/final.json`), and then ran one pre-registered held-out test: 448 deals per mode (896 games), 408 layout families unseen in training and development. Result: double-open 768/32/96 against D1+B, 87.50% [85.38, 89.51], +338.0 Elo [+306.6, +372.4]; four-dark 782/35/78/1 against DO2, 89.29% [87.39, 91.07], +368.3 Elo [+336.3, +403.4]; at or below the champions' time per move. This ticket commits that work as a record and makes the frozen HV1 players the champions of both hidden modes; it does not change them. CONTROLLER_PROVISIONED

## 依据

- 原生打印 the HV1 report, method, frozen registration and evidence summary: `docs/REPORTS/hv1.md`, `tests/hv1/METHOD.md`, `tests/hv1/final.json`, `tests/hv1/evidence.json`, `tests/hv1/README.md`.
- 原生打印 the HV1 code (players, search, training, referee, scoring, validation): `tests/hv1/frozen.h`, `tests/hv1/player.h`, `tests/hv1/arena.cpp`, `tests/hv1/score.py`, `tests/hv1/validate.py`, `tests/hv1/test_stats.py`.
- 原生打印 local ledgers, models and binaries of the run: `data/derived/hv1/` CONTROLLER_PROVISIONED.
- Players receive only their Observation「inline SeatPosterior seat_posterior(const Observation& view,const OpeningMarks& marks,」：`belief/seat_posterior.h:236`.

## 待测

- None: the run is complete; verification re-runs HV1's own statistics tests and its evidence check on the local ledgers.

## 设计选择

- Commit the code and report unchanged; the 1.4 GB of local ledgers, models and binaries stay in `data/derived/hv1/` (local only, red line 8). CONTROLLER_PROVISIONED
- Verification entry `tests/verify/hv1-hidden-arch.py` runs `tests/hv1/test_stats.py` and `tests/hv1/validate.py verify hv1e` directly (the full check already holds the CPU lock).
- Known style debt (ten functions above the length limit, one test header that depends on include order) is recorded in HV1's own check file and left for a follow-up; it is test code, not product code.

## 约束

- Red line 5 and C20: HV1's isolation tests (enemy and partner hidden layouts swapped) passed before every test match; true identities were used only as training labels from finished games and for diagnosis.
- C15: HV1 does not solve guessed layouts as if known; per-seat observation histories are separate.
- Red line 8: no layouts, records or identifiers are committed; only code, method, registration and aggregate evidence.
- No product code changes.

## 做什么

1. Commit `tests/hv1/`, `docs/REPORTS/hv1.md` and the verification entry on branch `codex/hv1-hidden-arch`.
2. Run the verification and the ticket's full check; merge.

## 验收（预登记）

1. `tests/hv1/test_stats.py` passes and `tests/hv1/validate.py verify hv1e` reproduces the frozen evidence.
2. Ticket Fast and full checks exit 0.

## 结构变化（行为票）

- Seats, collisions, flags, caches: none changed by this ticket; it records an already-run experiment.

## 门的盲区

- The verification re-checks the recorded evidence and ledgers; it does not replay all 1,792 games.

## 范围

`tests/hv1`, `tests/verify/hv1-hidden-arch.py`, `docs/REPORTS/hv1.md`, `docs/TICKET_HV1.md`, `ops/tasks/hv1-hidden-arch.json`.

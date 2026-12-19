# Ticket HG1 `hg1-human-games`: audit the local human game records and convert them into policy pre-training positions (brief format 2)

The user authorised (2026-12-15) local use of the ~4,800 local human game files for policy pre-training in HV4. Only about 1,137
games were used so far (opening prior). This ticket audits what parses and replays under our single rules core, and writes
observation-only training positions locally. Red line 8 applies throughout. CONTROLLER_PROVISIONED

## 依据

- Human records never leave the machine「人谱与棋谱档案 Human game records」：`docs/PUBLISHING.md:10`.
- Existing replay entry point in the rules core「inline State replay_initial(const Json& h, Rules& rules, IdentityVisibility* recorded_visibility=nullptr) {」：`sim/replay.h:14`.
- Existing archive audit that never exports player fields「"""Summarize local QQ replay evidence without exporting player fields."""」：`tools/audit_qq_archive.py:1`.

## 待测

- How many local records parse, in which modes, and replay legally to the end under the current rules (divergences counted, not fixed).

## 设计选择

- Reuse existing parsers and replay code; Python does not re-implement rules (rules come from the C++ core).
- Output: per replayed game, for each move, the mover's own Observation-derived features and the move played, written to `D:/junqi-lab/data/derived/human/` (local only), with opaque game ids. CONTROLLER_PROVISIONED
- Rule divergences between records and our core are counted by type; affected games are excluded, not patched.

## 约束

- Red line 8: no nicknames, accounts, file names or raw record content in logs, receipts, commits or chat; aggregates only. Records in `QIPAN/`, `junq/`, `Layout library/` and `data/raw/` are read-only.
- Red line 2: do not run 勇芳军棋迷 or touch its data. `tools/qq_shim` is not run, committed or deleted.
- Every run finishes within 60 minutes; heavy runs use `tools/cpu_lock.py`. No product code changes.

## 做什么

1. Inventory: count record files by format and mode (aggregates only).
2. Parse and replay through the C++ core; count legal completions and divergence types.
3. Converter: write observation-only (mover's view) positions and played moves for legally replayed games to `data/derived/human/`. CONTROLLER_PROVISIONED
4. Receipt with counts only.

## 验收（预登记）

1. Counts by format, mode, parse success, legal replay to the end, divergence types.
2. Position files written locally, with row counts; a privacy grep of the receipt and logs finds no record names.
3. Ticket Fast and full checks exit 0.

## 结构变化（行为票）

- None in the core.

## 门的盲区

- Human play may differ from HV1's; its value for pre-training is tested later in HV4, not here.

## 范围

`tests/hg1`, `docs/REPORTS/hg1-human-games.md`, `docs/TICKET_HG1.md`, `ops/tasks/hg1-human-games.json`.

# Ticket AR1 `ar1-archive-plan`: inventory of dead code and evidence, and a reference-checked archive plan (brief format 2)

The champions compile 54 files / 6,331 lines, 9.5% of the C++; `docs/REPORTS` holds 18.5 MB, 58% of the tracked bytes. The user's
old-version policy (decisions 2026-12-15) says to archive retired engines and move bulky evidence out of the working tree without
breaking any receipt. This ticket only inventories and plans; files move after the HV4 generation-0 gate (controller decision).
CONTROLLER_PROVISIONED

## 依据

- Old-version policy「- 旧版本处置」：`docs/decisions.md:1323`.
- Codebase audit result「| `size_audit.py` | codebase audit |」：`archive/lab/README.md:27`.

## 待测

- Which tracked files are dead: not in the include closure of the champions, the rules core, the web practice table or any tool that `tools/check.ps1` runs, and not read by any `tests/verify/*.py` that still must pass.

## 设计选择

- Read-only analysis. For every candidate path: who references it (includes, imports, verify scripts, receipts by path), whether a receipt's reproduction depends on it, and its proposed destination (archive branch, `archive/`, or a hashed local evidence store).
- Open task files under `ops/tasks/` whose tickets are finished or retired are listed with evidence for closing.

## 约束

- No file moves or deletions in this ticket. Red line 8: no human-record content in outputs.

## 做什么

1. Inventory with reference graph; 2. plan with per-path decision and expected size reduction; 3. receipt.

## 验收（预登记）

1. Plan lists each path with reference evidence; projected tracked-code and byte reduction; a dry-run that the full check would still pass.
2. Ticket Fast and full checks exit 0.

## 结构变化（行为票）

- None.

## 门的盲区

- A plan only; execution is a separate ticket after the gate.

## 范围

`docs/REPORTS/ar1-archive-plan.md`, `docs/TICKET_AR1.md`, `ops/tasks/ar1-archive-plan.json`.

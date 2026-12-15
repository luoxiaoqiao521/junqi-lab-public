# Ticket RV2B `rv2b-defaults`: switch the live default entry points to rule set version 2 (brief format 2)

Curriculum: applies to all stages (rules, not a player). The user decided on 2026-12-12 that the commander's death reveals the flag and that a draw comes after 71 moves without a collision. RV2 (archived `9dae805`) added `config/ruleset-selfplay-cw-v2.json` and `config/ruleset-cw-v2.json` and verified them against 10,840 + 12,837 recorded commander deaths and 42 + 46 recorded draws, without changing any default. V5 has now merged (`889495b`), so the live defaults can move to version 2. Historical configs stay untouched so archived results remain reproducible.

## 依据

- 原生打印 the repo-wide search for callers of the version-1 profile files (the full 调用方 list; this ticket changes only the live defaults among them): `build/dispatch/rv2-callers.txt`.
- The practice launcher picks the profile by mode and direction「$profile=if($practice){'ruleset-selfplay'}else{'ruleset'}」：`start-mvp.ps1:58`, adds `-cw` for clockwise「if($Direction -eq 'cw' -and !($ArchiveFile -or $ArchiveFlagReveal -or $ArchiveQQ)){$profile+='-cw'}」：`start-mvp.ps1:59`, and today patches the flag reveal on at run time「$rules.experimental.'marshal_death.reveal_flag'=$true」：`start-mvp.ps1:65`.
- The ladder's level defaults「second ? "config/ruleset-selfplay-cw.json" : "config/ruleset-cw.json";」：`sim/ladder.h:252`.
- The arena runner's default「parser.add_argument("--rules", type=Path, default=ROOT / "config/ruleset-selfplay-cw.json")」：`tools/arena_runner.py:250` — this runner drives the frozen v3 yardstick (C12) and the sealed confirmation tables (C13), so it stays on version 1.
- The release package copies a fixed list of rule files「foreach($f in @('ruleset.json','ruleset-selfplay.json','ruleset-cw.json','ruleset-selfplay-cw.json','ruleset-selfplay-reveal-cw.json','observation.json','dp-practice.json')){」：`tools/package.ps1:6`.
- The engineering check allow-lists config files「allowed.update({'config/ruleset-cw.json','config/ruleset-selfplay-cw.json','config/ruleset-selfplay-reveal-cw.json','config/dp-practice.json'})」：`tools/check_engineering.py:65`.
- The frozen reference game log is produced with the historical profile and must not change「ROOT / 'build/junqi.exe', 'simulate', '42', log, ROOT / 'config/ruleset.json',」：`tools/frozen_gates.py:32`.

## 待测

- Which tests pin the practice-launcher or ladder outputs byte for byte (for example the "default and practice replay 4/4 byte-identical" check used by V5): step 0 lists them. Their expected values change on purpose; each is updated with the old and new hash printed in the receipt, and the change explained (draw limit 70 -> 71; reveal now from the profile rather than a run-time patch). Anything else that changes is a stop.
- Whether the run-time reveal patch in `start-mvp.ps1` becomes a no-op under version 2 (expected) and can be removed without changing practice games other than through the draw limit: step 0 checks on 5 seeds.

## 设计选择

- Switch only live defaults: `start-mvp.ps1` (clockwise practice and normal profiles -> the `-cw-v2` files), `sim/ladder.h:252` defaults, `tools/package.ps1` (ship the two v2 files in addition to the old ones), `tools/check_engineering.py` allow-list.
- Do not change: `config/ruleset*.json` version-1 files, `tests/golden_seed42.sha256`, the C1 audit baseline, historical ticket configs (`tests/ib`, `tests/dp`, `tests/eg`, `tests/fv`, `tests/nb`, `tests/rt`, `tests/v3n`, `tests/vf`, `config/ev-*.json`, `config/*-*.json` of archived tickets), the archive-replay modes of `start-mvp.ps1` (`ArchiveFile`, `ArchiveFlagReveal`, `ArchiveQQ`) and counter-clockwise mode.
- Remove the run-time reveal patch only where the selected profile already sets the reveal; keep the evidence string semantics in logs.

## 约束

- C12 and C13: `tools/arena_runner.py` (frozen v3 yardstick, sealed confirmation tables) keeps its version-1 default; it is out of scope.
- Red line 6: rules marked pending stay pending; no claim of full QQ compatibility.
- Golden log and C1 audit byte-identical; only the listed default entry points change.
- Do not touch files of the parallel tickets (`tests/forge`, `config/forge.json`, `tools/ticket_lint.py`, `tools/worktree_assets.py`, `ops/worktree-assets.json`, `tests/inv/brief_lint.py`, `docs/DISPATCH_TEMPLATE.md`).

## 做什么

0. List byte-pinned tests of the defaults; check the reveal patch on 5 seeds; report conflicts once.
1. Switch the defaults as listed; update the pinned expectations with old/new hashes and reasons.
2. A practice-launcher smoke run in each mode (four-dark, four-dual, four-full, single-dark) shows `rules_hash` of the v2 files in the log header.
3. Update `docs/RULESET_DRAFT.md` to name the live defaults.

## 验收（预登记）

1. Golden log and C1 audit unchanged; version-1 files unchanged; historical configs unchanged (diff list empty outside the scope).
2. All four practice modes start on version 2 (log headers show the v2 rules hash); counter-clockwise and archive modes unchanged.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: unchanged. Collisions and flags: the commander's death reveals the flag in all live defaults (four-dark practice already did by patch); the draw comes at 71 instead of 70. Caches: none.

## 门的盲区

- Header checks catch a default left on version 1; they cannot catch a historical script that should also have moved (those stay on version 1 by design, listed in the receipt).

## 范围

`start-mvp.ps1`, `sim/ladder.h`, `tools/package.ps1`, `tools/check_engineering.py`, `docs/RULESET_DRAFT.md`, `docs/TICKET_RV2B.md`, `docs/REPORTS/rv2b-defaults.md`, `ops/tasks/rv2b-defaults.json`, `tests/verify/rv2b-defaults.py`, `tests/cw2/check_launcher.py`, `tests/verify/cw2-default-entries.py`.

## 裁定（主控 2026-12-13）

Controller ruling (RV2B step 0, all three items; append this text verbatim to docs/TICKET_RV2B.md under a new heading "## 裁定（主控 2026-12-13）", and apply item 1 to ops/tasks/rv2b-defaults.json yourself in your branch):
1. Scope: add tests/cw2/check_launcher.py and tests/verify/cw2-default-entries.py to "allowed" in ops/tasks/rv2b-defaults.json (and to the brief's 范围). Update their pinned expectations on purpose; print old and new values in the receipt (ladder fingerprints 1126451285578360830 -> 9303530919967508622 and 4493495200050442548 -> 16911164571526809060, evidence_status, release list) with the reason (v2 profiles: flag reveal from the profile, draw at 71).
2. Observation config: approved. Version 2 sets the reveal, so the live clockwise defaults use the existing config/observation-reveal.json. Package it and add it to the engineering allow-list; practice keeps its id and evidence semantics; single-dark keeps its own per-match hash (core/rules.cpp:125). Do not modify observation-reveal.json itself.
3. Historical gates: keep tests/verify/rv2-rules.py and tests/verify/fx-v3-full-proof.py unchanged; they certify their archived commits. State in the receipt that they are re-runnable at those commits. Confirm that the ticket's Fast and full checks do not invoke them; if they do, stop and report instead of editing them.
The two extra callers your search found (config/ev-confirm-v5.json, tests/verify/rv2-rules.py) stay on version 1. Proceed with steps 1-3 and stop with a Format R receipt.

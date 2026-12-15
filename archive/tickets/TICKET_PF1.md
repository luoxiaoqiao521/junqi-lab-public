# Ticket PF1 `pf1-preflight`: mechanical pre-flight checks for briefs, a pre-registered skip-formal rule, and layout-library assets (brief format 2)

Process tooling, no curriculum stage (no player or rule change). Two of the three step-0 stops on 2026-12-12 were controller brief errors that a machine could have caught before dispatch: I038 (a brief mixed "4 rotations" with "400 deals = 800 games" and cited an asset path the asset tool rejects) and I039 (a sequential gate that could never be reached: with elo1 = +20 the earliest possible H1 acceptance is deal 53, yet the brief demanded halving 200 games). A third cost: the V5 formal run (about 40 minutes) re-confirmed a pilot that had already cleared its bar by a wide margin (98.5%, lower bound 96.3%, against a 55% gate). This ticket turns all three into lint checks and a written rule.

## 依据

- 原生打印 the two issue rows that motivate this ticket: `ops/issues.jsonl` (rows I038 and I039).
- The ticket linter's format-2 checks live in one function「def format2_errors(root, baseline, text, content, evidence):」：`tools/ticket_lint.py:71`; the existing pilot check only looks for words「if pilot and not ('停票' in pilot and '预测' in pilot):」：`tools/ticket_lint.py:111`.
- Strength gates are detected by keywords「STRENGTH = re.compile(」：`tools/ticket_lint.py:20`.
- The asset tool hard-codes its allowed folders「if not re.fullmatch(r'(?:build/private|data/derived/c3-human-layout-prior)/[a-zA-Z0-9_.-]+',」：`tools/worktree_assets.py:72`.
- 原生打印 the layout library manifest that must become provisionable: `data/derived/layout-lib/manifest.json` (layouts.txt file SHA-256 cbe65b2796a5d9ca8ebf63333046b7e6c3468cc404f192a48be7886c79265346).
- 原生打印 existing synthetic brief-lint cases to extend: `tests/inv/brief_lint.py`.

## 待测

- Whether a machine-readable line can be added to briefs without breaking the 23 existing archived briefs: step 0 runs the new linter over every brief in `archive/tickets/` and `docs/TICKET_*.md`; new checks apply only to briefs that contain the new lines or to tickets whose JSON has `"brief_format": 2` and a baseline after this ticket's merge. If any archived brief would fail, the check must be scoped so it does not, and the receipt lists which.

## 设计选择

- Machine-readable lines (English keys, one per line, inside the relevant section) so the linter does arithmetic instead of guessing from prose:
  - `SEQUENTIAL: elo0=<x> elo1=<y> alpha=<a> beta=<b> unit=<deal|game> cap=<n> [deadline=<n>]`. The linter computes the earliest decidable sample `n_min = ceil(ln((1-beta)/alpha) / ln(s1/s0))` (logistic Elo to mean score; one sample per unit, upper bound as in the FG step-0 proof) and fails if `deadline < n_min` or `cap < n_min`. It prints `n_min` in the lint output either way.
  - `SCALE: deals=<n> games_per_deal=<k> games=<m>`. Fails unless `n*k == m`; every number in the brief of the form "<m> 局"/"<m> games" that sits next to a `deals=` claim must match.
  - `SKIP_FORMAL: min_pilot=<n> margin=<pp>`. Optional. If present, the formal run is skipped when the pilot has at least `min_pilot` units and its 95% lower bound clears the gate by at least `margin` percentage points; the linter checks both fields are present and positive, and that a strength gate exists in 验收.
- Asset paths: any path under `data/derived/` or `build/private/` cited in a brief must be either provisionable by the asset tool or explicitly marked `CONTROLLER_PROVISIONED`. The asset tool's allow-list moves from the regex into `ops/worktree-assets.json` as a list of allowed prefixes, adding `data/derived/layout-lib`; `layouts.txt` and `manifest.json` are added with their SHA-256.
- Written rules go into `docs/DISPATCH_TEMPLATE.md` (format-2 section): the three line formats, the skip-formal rule, and that a sequential gate's deadline must be at or above `n_min`.

## 约束

- Red line 7: report only this ticket's evidence. Red line 8: the layout library's contents never appear in logs or receipts; only counts and hashes.
- No change to players, rules, observation configs, golden logs or the C1 audit (byte-identical).
- Must not touch files of the parallel tickets (`tests/forge`, `config/forge.json`, `start-mvp.ps1`, `sim/`, `tools/arena_runner.py`, `tools/package.ps1`, `tools/check_engineering.py`).

## 做什么

0. Run the planned checks against all existing briefs (待测); list conflicts once.
1. Implement the three line checks and the asset-path check in `tools/ticket_lint.py`; extend `tests/inv/brief_lint.py` with synthetic cases: the I039 brief (deadline below `n_min` must fail; `n_min` printed as 53 for elo1=+20, α=β=0.05, unit=deal), the I038 brief (400 deals × 4 rotations vs 800 games must fail), a consistent brief (passes), an uncited asset (fails), a `CONTROLLER_PROVISIONED` asset (passes), a malformed `SKIP_FORMAL` (fails).
2. Move the asset allow-list into `ops/worktree-assets.json`; add the layout library; show `python tools/worktree_assets.py <scratch worktree>` provisioning `data/derived/layout-lib/layouts.txt` read-only with the right hash.
3. Update `docs/DISPATCH_TEMPLATE.md`.

## 验收（预登记）

1. All synthetic cases behave as listed; the I039 case prints `n_min=53`.
2. Every existing archived and live brief still passes (or the receipt lists the scoped exceptions).
3. Asset provisioning of the layout library works with hash verification.
4. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats, collisions, flags, caches: not applicable — linter and asset tooling only; no game logic is touched.

## 门的盲区

- The sequential check catches unreachable deadlines and caps; it cannot catch a badly chosen δ or an underpowered pilot.
- The scale check catches arithmetic contradictions in declared lines; it cannot catch prose that never declares a `SCALE` line.

## 范围

`tools/ticket_lint.py`, `tools/worktree_assets.py`, `tests/inv/brief_lint.py`, `ops/worktree-assets.json`, `docs/DISPATCH_TEMPLATE.md`, `docs/TICKET_PF1.md`, `docs/REPORTS/pf1-preflight.md`, `ops/tasks/pf1-preflight.json`, `tests/verify/pf1-preflight.py`.

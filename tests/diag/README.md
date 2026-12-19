# DG1 offline diagnostics

Build in the ticket worktree. Point `--assets` at the checkout holding the local library, models and self-play records.
Each fresh build tag creates a directory under `data/derived/diag/` with MSVC binaries and a hash manifest.
Use the shared lock for builds and runs. Keep any redirected results under that same local tree.

```powershell
$assets = 'D:/junqi-lab'
$lock = "$assets/tools/cpu_lock.py"
$py = (Get-Command python).Source
$bin = "$assets/data/derived/diag/current"
python $lock -- $py tests/diag/build.py current --assets $assets
python $lock -- "$bin/blunder_mine.exe" --assets $assets --dark 1 --begin 200 --end 210 --stride 2 --workers 10 --candidate-width 3
python $lock -- "$bin/coop_audit.exe" --assets $assets --dark 1 --begin 200 --end 210
python $lock -- "$bin/headroom.exe" --assets $assets --dark 1 --begin 200 --end 201 --workers 2 --mode wrong --wrong 0.2
```

All native tools require `--dark` (0 double-open, 1 four-dark), `--begin` inclusive and `--end` exclusive.
They use development split 1 only. `--workers` defaults to 1 and accepts up to 32.
Each command emits a single diagnosis aggregate. Missing, mismatched or incomplete games fail the whole replay.
Keep these measurements separate from playing-strength ledgers.

- **Judge.** `--dir` selects an HV2 record set (default `h1`). Sample from ply 0 every `--stride` plies (default 1).
  `--judge-cap`, `--judge-depth`, `--judge-width` default to 8000, 10, 3. The corresponding `--candidate-*`
  settings start at the frozen HV1 profile. `--candidate-ext` allows 0–4 threat extensions per line (default 0).
  Both searches see the same filtered history. A matching move has zero loss. Different moves count toward
  `eligible` only at equal completed depth. `big` requires loss strictly above 3. `fixed` and `unchanged` count
  candidate agreement with the judge and the recorded move on these errors. `big_features` sums, in order,
  recorded/judge captures, approaches to own HQ, enemy HQ hits, then threats at own HQ, team reach at enemy HQs
  and live pieces. The judge/candidate arrays give cap, depth, width and (candidate only) extensions.
- **Cooperation.** Same `--dir`. `cap` and `strong` count captures including mutual removals by team then defender
  seat, with division or higher in the second array. `results` counts team 0 wins, team 1 wins, draws, truncations.
  Exit counts and ply sums are by seat. Reasons use the core enum. `first_wdlt` is from the team opposing the
  first eliminated seat. Simultaneous first exits and no exit are separate.
- **Headroom.** Play both team assignments against frozen HV1. Only the referee intervenes in a disposable root
  position. The control player and all listeners get their usual filtered observations. `--model` optionally
  applies an HV3 belief model before intervention. `--mode` accepts `none` (control), `all`, `enemy`, `partner`,
  `flag`, `mine-bomb`, `top` (division+), `moved`, `moved-top`, `wrong` (requires a within-seat swap share
  `--wrong` in [0,1]) or `probe` (one extra expected reveal per `--rate` plies per seat, default 16).
  `--alpha` blends revealed rows, default 1. As in the archive, category exclusions still apply at lower doses.
  `restored_seats` counts failed inventory constraints. Nodes and moves list diagnosis then control.

## Fixed-input parity

```powershell
python $lock -- $py tests/diag/build.py archive --assets $assets --reference
python $lock -- $py tests/diag/parity.py --assets $assets --reference archive --workers 10
python $lock -- $py tests/diag/parity.py --assets $assets --reference archive --workers 10 --build current
```

Repeat the two parity commands with `--extended` for the remaining modes, half-dose and candidate extension.
Use `--dark` and `--case` to select individual checks. The archived controls run only inside the comparison
harness, which captures their rows in memory and saves only aggregates. A forced include changes the control's
output precision to round-trip doubles. All compared values, including ordered loss sums, must match exactly.
The base suite uses both visibility modes, 10 deals [200,210) at stride 2 for mining, candidate width 3, and
all moves for cooperation. Headroom uses deal 200 with both assignments. Extension uses stride 5 on deal 200.

## Daily report

One history file covers one player family, visibility mode and layout regime. Ledger paths in history resolve
relative to that file. Use consecutive generation numbers. `predecessor` records a match against the preceding
generation. For progress, supply a dedicated 1,600-game match against the generation three steps back and
the prediction frozen for that window. Use an explicit null prediction before a curve exists. Curves measure
compute per move in one common unit against a fixed anchor. The three anchor keys are `hv1`, `hv3`, `hv3_reduced`.
This short synthetic example deliberately leaves some decisions undetermined.

```json
{
  "generations": [
    {"generation": 3, "anchors": {"hv1": "a3.jsonl"},
     "progress": {"against": 0, "ledger": "g3-g0.jsonl", "prediction_elo": null}},
    {"generation": 4, "predecessor": "g4-g3.jsonl", "anchors": {"hv1": "a4.jsonl"},
     "progress": {"against": 1, "ledger": "g4-g1.jsonl", "prediction_elo": 105}}
  ],
  "curves": {"hv1": [{"compute": 1000, "ledger": "c1.jsonl"}, {"compute": 2000, "ledger": "c2.jsonl"},
                     {"compute": 4000, "ledger": "c4.jsonl"}]}
}
```

Use the HV4 registry format `{"screens":[{"games":400,"score":0.49},{"games":400,"score":0.51}]}`.
The following command assumes the registry, history and screen are in the local working directory.

```powershell
python tests/diag/test_report.py
python tests/diag/report.py --registry screens.json --history history.json `
  --drop-limit .05 --slope-min 46 --slope-points 3 --progress-span 3 --progress-games 1600 `
  --prediction-fraction 1/3 --floor-elo 30 --progress-streak 2 --cusum-min 3 `
  --cusum-reference first --cusum-k .012 --cusum-h .10 screen.jsonl
```

- Each screen argument is separate, in input order. Rows use integer `units` 2/1/0 from the candidate's
  perspective. Supply both swaps for each `pair` when paired. Core `result=4` is counted separately and
  scores half. With units alone a half point is a draw. Reported SE uses sample variance over games. The
  optional pair SE uses whole-deal means. Registry variance minus mean binomial sampling variance, floored at
  zero, gives τ². The weight on the observed difference from 0.5 is τ²/(τ²+SE²), zero when τ² is zero.
- Tripwires use raw scores. A drop requires a predecessor score above 0.5 and a loss strictly over 5 percentage
  points against the same anchor since the prior generation. Each anchor has a separate downward CUSUM
  `max(0, previous + reference - score - k)`. Reference uses the first observation or the first three
  (`mean3`). Monitoring starts after calibration. A peak at or above h from observation 3 onward stays flagged.
  Missing latest data or insufficient observations give `undetermined`.
- Fit ordinary least squares of anchor Elo on log₂(compute per move) after at least three budgets spaced
  by a factor of two or more. Below 46 Elo per doubling triggers. As in HV4, clamp only Elo inputs to
  [0.0001, 0.9999]. A progress alarm requires two consecutive three-generation gains strictly below one third
  of the respective predictions, or below 30 Elo for windows preceding the curve. Missing or wrong-sized
  measurements remain undetermined. The report has no side effects on promotion or scheduling.

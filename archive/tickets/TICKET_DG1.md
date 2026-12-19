# Ticket DG1 `dg1-diagnostics`: tracked, lint-clean diagnostic tools and a daily report for the HV4 loop (brief format 2)

The lab tools that produced the HV3-era evidence are archived as untracked-style sources in `archive/lab/hv3-scratch/` (not built,
not linted). HV4 needs a few of them as maintained tools, plus the daily report and tripwires agreed for the automatic loop
(decisions 2026-12-15). CONTROLLER_PROVISIONED

## 依据

- Judge error mining and mechanism probes「| `blunder_mine.cpp`, `mech.py` | judge error mining and mechanism probes |」：`archive/lab/README.md:23`.
- Cooperation and team-evaluation audits「| `coop_audit.cpp`, `team_eval_dump.cpp` | cooperation and team evaluation |」：`archive/lab/README.md:24`.
- Data-volume rule to apply before scaling runs「- 数据量规则」：`docs/decisions.md:1324`.

## 待测

- Whether the maintained tools reproduce the archived results on the same inputs (blunder mining aggregates on dev games 200-209).

## 设计选择

- Rebuild under `tests/diag/` on top of `tests/hv1` and `tests/hv3` headers: judge error miner (with candidate probe), cooperation audit, and the headroom ladder's reveal modes. Functions within the 60-line limit; no env-switch sprawl: options as arguments.
- `tests/diag/report.py`: daily report from match ledgers: W/D/L, draw rate, score and SE, empirical-Bayes shrinkage against a screen registry, CUSUM on anchor scores, and the tripwire checks (anchor drop > 5 points, slope rule).

## 约束

- Red line 5: diagnosis may use truth; tools label such outputs as diagnosis and never feed truth to a player.
- Red line 8: outputs stay in `data/derived/`; receipts carry aggregates only.
- Every run finishes within 60 minutes; heavy runs use `tools/cpu_lock.py`. No product code changes.

## 做什么

1. Port the miner, the cooperation audit and the reveal modes into `tests/diag/` with a build script.
2. Reproduce archived aggregates on a small fixed input and record the comparison.
3. Write `report.py` with the tripwire checks and a unit test on synthetic ledgers.

## 验收（预登记）

1. Reproduced aggregates match the archived run within its sampling noise (identical where deterministic).
2. Agent lint and the ticket Fast and full checks exit 0.

## 结构变化（行为票）

- None in the core.

## 门的盲区

- Tools only; no strength claim.

## 范围

`tests/diag`, `docs/REPORTS/dg1-diagnostics.md`, `docs/TICKET_DG1.md`, `ops/tasks/dg1-diagnostics.json`.

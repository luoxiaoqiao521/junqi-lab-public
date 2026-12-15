# Lab record: HV3 and the search for the next generation (2026-12-14 to 12-15)

Snapshot of the controller's untracked experiment tree (`build/scratch_voi/`), kept here so the results reported in
`docs/decisions.md` and `docs/REPORTS/hv3.md` stay reproducible. Not compiled by the build or linted; the
champion code lives in `tests/hv1/` and `tests/hv3/`. Data, models and ledgers stay local in `data/derived/`
(red line 8). Scripts assume the repo root as working directory and build into `data/derived/hv2/`.

## Contents
- `hv3-scratch/`: diagnosis and experiment sources (scratch player with env-switched variants).
- `prereg/`: pre-registrations of held-out tests (hashes and rules written before the runs).
- `runs/`: the queue scripts that produced the screens below.
- `consult/`: briefs sent to Gemini and its answers (aggregates and code references only).

## Tools and what they established
| Tool | Purpose | Key result |
|---|---|---|
| `arena.cpp` + `player.h` (env `VOI_*`) | truth-injection headroom ladder | all enemy identities 96.1/95.3%; moved pieces 75.0/69.5%; 20% confident errors -9 pts |
| `belief3.h`, `probe_dump.cpp`, `probe_fit.py` | HV3 root belief (promoted, see `tests/hv3/`) | four-dark held-out 57.5% (+52.5 Elo) |
| `curve.py`, `memo.py`, `families.py`, `move_dump.cpp`, `evidence_probe.py` | belief plateau diagnosis | ~0.01 log-loss per data doubling; layout memorisation ~0.011; feature families and per-move evidence add <= 0.012 |
| `blind_arena.cpp` | concealment ceiling | opponent blind to our behaviour: 62% four-dark, 67% double-open |
| `search.h` variants (env `INFO*`, `TIE_*`, `CONCEAL_K`, `ANTI_EPS`, `READER_PUB`, `FOCUS_K`, `THREAT_EXT`, `RISK`, `BELIEF_TAU`, `KNOWN_WIDTH`, `OPT_*`) | leaf/root terms and search budgets | none confirmed on fresh deals; compute ceiling (judge everywhere) 54.1% / 51.25% |
| `reply_audit.cpp`, `reply_dump.cpp`, `reply_fit.py` | reply-law accuracy | actual reply in top 2: 44% (law), 47% (learned ranker) |
| `blunder_mine.cpp`, `mech.py` | judge error mining and mechanism probes | big errors 0.9-1.0% of decisions carry 57-74% of loss, mostly missed flag-level gains; width 3 fixes 66% |
| `coop_audit.cpp`, `team_eval_dump.cpp` | cooperation and team evaluation | first seat elimination wins 87-89%; team-synergy features fail the 2% offline gate |
| `time_split.cpp`, `build_fast.py`, `net_bench.cpp` | speed | search is ~95% of a move, reply laws 45-50%; compiler flags 0%; NNUE-style node ~5.5 us |
| `netdata.h`, `net_dump.cpp`, `net.h`, `net_train.py` | expert-iteration generation 0 (in progress) | label audit: 22.2% depth inversion in raw root scores, so v2 labels use same-depth moves only |
| `size_audit.py` | codebase audit | champions compile 54 files / 6,331 lines = 9.5% of C++ |

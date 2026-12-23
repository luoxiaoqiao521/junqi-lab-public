# Property tests: every bug we have fixed, as a rule that must hold

```
python tests/properties/run.py            all rules on the code as it is (about 10 s, CPU only)
python tests/properties/run.py --prove    also against the old, broken code: each rule must reject it (about 20 s)
python tests/properties/run.py --seed 7   other random cases      --list, --only ID ...
```

A rule counts only if `--prove` shows that it fails on the old behaviour. The old code is made from the current file by putting the
fixed lines back (`source()` in `base.py`); if those lines are gone, the proof fails with `Stale` and the test must be rewritten.
When a bug is fixed: add a row here and a property in `props_*.py`, in the same commit as the fix.
Needs `build/venv-rocm` and `data/derived` (taken from `D:/junqi-lab` when this checkout has none). `JUNQI_DJ` and `JUNQI_DJ_TRAIN`
name the DeepJunqi checkouts for search and for training (default `D:/junqi-dj` for both).

## Bugs with a test

| Bug | Fixed in | Property |
|---|---|---|
| One game at the length limit ended the whole batch; unfinished games were scored as draws (561 draws, 44 real) | junqi-dj-tac `move_train.py` collect | `one-game-ends-alone` |
| The loop read those wrong draws as "this branch lost" | `tools/generation.py` train, miscounted | `wrong-draws-stop-the-loop` |
| Mid-game starts were booked with four full armies | junqi-dj-tac `move_train.py` game_seat_worth | `material-from-the-start` |
| A short last group of minibatches made too small a step | junqi-dj 8e3d978 | `short-last-group` |
| Mid-game starts of counterclockwise games must be mirrored for the network | junqi-dj 0993a37 | `mirrored-start` |
| In long games a win became worth less than a draw | junqi-dj eaeae4d | `long-win-beats-draw` |
| Test layouts were in the attack starts, visible only after mirroring (431 of 1,117) | `tests/p3b/openings.py` | `no-test-layout-in-starts` |
| Starts were chosen because a flag was captured later | `tests/p3b/openings.py` visible | `start-not-from-the-future` |
| The guesser's library held 77% of the layouts it was tested on | `tests/p3b/guess_sampler.py` factory_human_games | `no-test-game-in-library` |
| A model that only beat its parent was adopted | `tools/generation.py` decide | `stronger-means-outside-too` |
| Promotion and training on random layouts | `tools/promote.py`, `tools/datapanel.py` | `promotion-needs-human-layouts`, `panel-refuses-random-layouts` |
| Models picked on 20 lucky deals | `tools/promote.py` | `luck-is-not-strength` |
| The "moved" text: every '0' counted as true | `tests/p3b/human_vs_model.py` | `moved-flags` |
| The "moved" text was read from the front; it is a bitset, last square first (found 2026-12-22 by the test above) | `human_vs_model.py`, `bomb_info.py`, `oracle_ext.py` | `moved-flags-order` |
| Replayed batches broke on records that stop early (the batch judge does accept resignations) | `tests/p3b/human_vs_model.py` | `record-ends-early` |
| Playouts cut at 400 plies counted as draws (found 2026-12-22) | `tests/p3b/human_vs_model.py` playout | `unfinished-is-not-a-draw` |
| The network's value was taken for one number; it is loss, draw, win | `tests/p3b/plan_search.py` | `value-is-win-minus-loss` |
| An action from a square to itself was used to build the rotation map | `tests/p3b/info_value.py` | `rotation-table` |
| Clearing a bit of an unsigned candidate mask overflowed | `tests/p3b/info_value.py` | `told-kinds-fit` |
| Coordinates were used as the mirror map, so kinds landed on other pieces | `tests/p3b/identity_probe.py` | `mirror-map` |
| "Unsure" was passed on as "not a bomb" | `tests/p3b/oracle.py` 81c43b12 | `unsure-is-not-no` |
| A noisy result was reported as a no | `tests/p3b/probe_payoff.py` verdict | `noise-is-not-a-no` |
| Contact along the rails was missing from the clues | `tests/p3b/clues.py` geometry | `rail-contact` |
| Stuck seats left later in our engine than in DeepJunqi's (D08) | `core/state.cpp` ebd6d5bb | `stuck-seat-both-engines` |
| A seat walled in by its own mines stayed in the game | junqi-dj bcb09cc, 2347f14 | `walled-in-seat` |
| The two games of a pair had different openings | junqi-dj fa7bdc0 | `paired-same-opening` |
| Cutting the history for a shorter memory left a wrong event count | junqi-dj 23e8a5b | `short-history-window` |
| Windows fell asleep during an unattended run | `tools/djservice.py`; missing in `search_match.py` until 2026-12-22 | `stays-awake` |
| Helpers started by pythonw popped up windows (came back in the new panel, which also could not find them) | `tools/datapanel.py` f848cf63 | `panel-uses-console-python` |
| Agreed directions ended as text; "done" was said by hand | `tools/approved.py` | `no-compute-without-finish-test`, `done-means-tests-pass` |
| Commands naming private paths were run as "[redacted]" (I041) | the lock tool, 3ad7a7a2 | `private-paths-only-hidden-in-logs` |
| The CPU lock had no queue; a check starved for 52 minutes | the lock tool | `first-come-first-served` |
| Jobs with several lines per case were called failed | the queue tool, 13e42605 | `rows-per-case` |
| When the text search itself failed, the publish check called every file clean | `tools/publish_check.py` find_terms (overhaul 2026-12-22) | `failed-scan-is-not-clean` |
| (new cache, guarded before it can go wrong) files found clean are searched again when the private terms change | `tools/publish_check.py` clean_blobs | `clean-list-follows-the-terms` |
| (new parallel runs, guarded) two checks of the same tool never overlap, because promote.py writes a cache | `tools/approved.py` run_all | `checks-of-one-tool-in-order` |
| The register, plans, session states and the isolation cache were overwritten in place: a crash or a full disk left half a file | `tools/safe_file.py` (overhaul 2026-12-22) | `no-half-written-state` |
| One crash in another GPU program ended generation 3 (2026-12-22 22:51): the driver resets for all, and an evaluation was tried only once | `tools/generation.py` scores; junqi-dj-fast `agent.py` refuses out-of-range moves before the GPU sees them | `crashed-evaluation-is-replayed`, and `test_out_of_range_moves_never_reach_the_gpu` there |
| The first private term of a list saved by Notepad was never found | `tools/publish_check.py` 36efcbe | `first-private-term-counts` |

## Fixed bugs without a test here

| Bug | Why |
|---|---|
| Missed wins in one move (W1), belief masks that ruled out the true kind, contact and retirement rules of our C++ engine | tested by `tests/inv` and the compiled fixtures (`inv_invariants`, `w1_immediate_win`, `c2_evidence_tests`); they stay as long as that engine does |
| Queue: partial, stale and failed jobs, leaked environment flags, detached runs | tested by `tests/inv/run_queue.py` |
| C0 sampled only early positions; EV compared only proposed moves (I036); carriage returns in arguments (I043); B9 kept the wrong best model; C1w name clash; prefix replay of branches (c999c7f3); merge tool copied caches | the code is retired |
| Sampler found no board on 5.6% of positions (I013) | old engine's sampler; reduced to 1.5%, not a wrong result |
| "11,300 positions/s" in fp32 | a wrong measurement by hand, no code |
| Two DeepJunqi tests that fail (two-rank resume always, zero timer now and then) | upstream tests that also fail on the original code; not fixed |
| Two-dark fixes, web page and QQ import of DeepJunqi | not used by this project; upstream has its own tests |
| The GPU sampler replays only the active prefixes (0993a37, second half) | needs the compiled CUDA judge; upstream test |
| Rows of `ops/issues.jsonl` about briefs, estimates, consults and sessions | working habits, not code |

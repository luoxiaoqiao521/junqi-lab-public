# P0b DeepJunqi external yardstick — state (trunk junqi-lab-40, 2026-12-19)

Goal: HV11 vs DeepJunqi (DJ) released four-dark policy, after dual-referee lockstep (200 games, 0 differences).
Source: build/quarantine/deepjunqi (zip sha256 e92d8d37..., Apache-2.0; not executed yet). Weights not downloaded yet
(HF jimzhouzzy2006/DeepJunqi: junqi-policy-gen18118-obs256.pt 14.8M, junqi-belief-v4-best.pt 24.5M; CC BY-NC-SA,
local yardstick only, no fine-tune/distill).

## Coordinate and seat mapping (derived from source, to be verified by edge-set isomorphism)
- Ours (core/board.cpp): node = 30*seat + 5*r + c, seats 0 S, 1 E, 2 N, 3 W (s+1 counter-clockwise), r 0 = front,
  c 0 = the player's left; centre 120..128 = grid rows 6,8,10 (top=north) x cols 6,8,10, row-major.
- DJ (docs/four-dark-rules.md): cell = 30*seat + 5*row + col, seats 0 N, 1 E, 2 S, 3 W (clockwise by id), row 0 =
  front, col = left-to-right on north's map rotated to each seat -> = the player's RIGHT-to-left -> col = 4 - c;
  centre 120..128 top-to-bottom, left-to-right (same as ours).
- Seat map ours->DJ: S0->2, E1->1, N2->0, W3->3. Turn order: our v2 "cw" = DJ clockwise (both S->W->N->E physically).
- Verify before anything else: map our road/rail edges through the formula and compare with DJ board() edges
  (196 road, 92 rail), and DJ's 1,024 rail paths with ours.

## Bridge design
- Trusted Python driver holds DJ judge.game_from_layouts(4 layouts, first); new arena stage `serve` holds our referee
  with the same layouts (mapped); every move is applied to both; compare per move: legality set of the mover,
  collision outcome, eliminations, flag reveal, done/winner. Any difference -> stop and log.
- DJ seats: four_dark_policy_inputs(game, history) -> policy (CPU; optional SearchPolicy arm). HV11 seats: `serve`
  answers with HV11's move from its own View (isolation as usual).
- Protocols, 100 pairs each (both seatings): library deals; DJ's 299 held-out human layouts (if shipped; else skip);
  each side its own layouts (HV11 chooser vs DJ setup net or library).

## Environment needs (record version/source/SHA-256 when installing)
- pybind11 (pip) and CMake (VS 2022 bundled cmake or pip cmake) to build DJ's junqi_four_dark_python module.
- DJ needs torch>=2.5; our build/venv-train has torch 2.4.1 pinned by torch-directml 0.2.5 -> separate venv
  build/venv-dj (torch 2.5+ CPU) for DJ inference; GPU not needed for 14.8M-param inference.

## Next steps
1. Download weights (record sha256) into build/quarantine/deepjunqi/weights.
2. Review native engine + bindings source; build in quarantine; verify edge isomorphism (mapping above).
3. Write `serve` stage + driver; lockstep 200 games (random legal moves for all seats first, then DJ policy).
4. Matches; report in docs/REPORTS/p0b-deepjunqi.md; decide P3A/P3B per PLAN_1219 thresholds.

## Progress 2026-12-19 (trunk junqi-lab-40)
- Weights downloaded (CC BY-NC-SA, local yardstick only): policy gen18118 sha256 e784bda5...612b7f (60.7 MB),
  belief v4-best sha256 5ddba211...aadb81 (98.1 MB); loaded with weights_only=True (DJ read_checkpoint).
- build/venv-dj: Python 3.12 venv, torch 2.16.0+cpu (download.pytorch.org/whl/cpu), numpy 2.5.5, pybind11 3.1.0,
  cmake 4.5.1, ninja 1.NAME-024 (PyPI). DJ native module built in quarantine (MSVC 2022, build/p1/build_dj.py); CMake
  script and engine reviewed: no network or process calls.
- Mapping verified: our road/rail edges map exactly onto DJ's (rail 92 equal, road|rail 288 equal).
- Lockstep (tests/p0b/bridge.py, exe p0b1 = arena serve stage): random-move games agree on legal sets, outcomes,
  flags, turn order and results for hundreds of plies; DJ immediate_no_move_elimination=1 matches ours far better
  than 0. Remaining divergence: rare late eliminations (DJ removes a seat with no legal move that ours keeps) ->
  rule difference to record in DIFFS; match games stop and are excluded on divergence (rate reported).
- DJ policy on CPU: ~25-45 ms/move (4 threads). First 15 match games (library deals, split 1 60000+): HV11 0/15.
- Running (WMI): lockstep200 (split 0 90000-90199), matchA/B (split 1 60000-60099, 100 pairs) -> build/p0b/.

## D08 fix (user 2026-12-19: "follow DeepJunqi's rule"; session fb744a, branch codex/d08-elim)
- Core option elim.no_legal_move = "eliminated_all_stuck_after_move" (Rules::eliminate_stuck_immediately): after
  every move that does not end the game by flag capture, every seat without a legal move on the same board retires
  at once (pieces removed); both teams out = draw. New rule hash (variant 3). config/ruleset-selfplay-cw-v3.json =
  v2 with this value. tests/do1/model.h accepts v2 or v3 and honours JUNQI_RULE_FILE (optional) over the plan's
  rule_file; the rule hash is printed in records.
- Lockstep vs DeepJunqi (immediate_no_move_elimination=1), random moves, split 0 90000-90199: v2 64/200 games
  diverged; v3 0/200 (build/p0b/lockstep200_v3.log; exe build/fw1/d08a.exe sha256 b02f8714...6bc993).
- Not switched by default: tests/do1/plan.json still names v2 (champion pins). Switching the default is the trunk's
  call at a clean boundary; QQ direct evidence for the rule still pending (stage B).

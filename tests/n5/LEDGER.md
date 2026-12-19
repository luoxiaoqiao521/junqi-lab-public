# N5 ledger (sub-agent n5, controller) — HV8 search-cap slope (N5b) and yardsticks (N15)

Diagnoses only, no promotion gate. HV8 = archive/lab/hv8/final.json (C1w arena tests/c1w/arena.cpp, JB off,
cap 1496, B5-0 chooser layouts build/b5/chosen.txt sha 6afcd285...). Outputs D:/junqi-lab/build/n5/.
Deals (ops/deals.json allocations, registered in tests/n5/arena.cpp before any game), split 1, 150 pairs each:
N5b cap 750 17600-17749; N5b cap 3000 17750-17899; N15 vs HV5 library 17900-18049; N15 vs HV3 library
18050-18199; N15 vs HV3 chooser 18200-18349.

## Build
- tests/n5/arena.cpp includes tests/c1w/arena.cpp verbatim (main renamed), so HV8 (C1w), HV5 (WithTerm),
  Chooser4, cmatch and the isolation harness are the frozen HV8 sources. Added: AltCap = HV8 with
  options.cap = N5_ALT_CAP (compile argument; the only difference), library match for any opponent, HV3 opponent
  = hv3::Hv3 on b3-1 with the base long_dark profile (as tests/b5/arena.cpp).
- tests/n5/build.py = HV8 compile profile (tests/c1w/build.py headers, flags, B7_SEARCH_CAP=1496) + /DN5_ALT_CAP.
  build/n5/n5c750.exe sha b083115c..., build/n5/n5c3000.exe sha dddb9d71... (stamps n5c*.build.json).
- N15 runs on n5c750.exe (HV8 at 1496 is the same in both binaries; the alt player is unused there).

## Checks before any game (build/n5/{checks,parity,manip}{750,3000}.json)
- Isolation, both binaries: HV8@1496 48/48 identical + repeat, contacts 48, visible 27/32 (= C1w isolation3);
  AltCap 750 48/48, visible 25/32; AltCap 3000 48/48, visible 27/32; HV3 48/48, contacts 48. Fallbacks 0.
- Parity (C1w stage): HV5 fingerprint 256 decisions nodes 401858, 104 vs tape; 450 extra identical. Both binaries.
- Manipulation (192 decisions from 64 HV8 self-play games on seeded generated layouts, no library deals):
| alt cap | nodes/move base / alt | nodes ratio | ms ratio | mean depth base / alt | moves changed |
| 750 | 1654 / 873 | 0.528 | 0.589 | 5.81 / 4.85 | 50/192 (26%) |
| 3000 | 1654 / 2983 | 1.803 | 1.850 | 5.81 / 6.54 | 24/192 (12.5%) |
  PASS: the cap binds in both directions (expected ~0.5x and ~2x; 3000 gives 1.80x because some searches
  finish depth 8 below 3000 laws).

## Pre-registration (written before any game)
- N5b: A = HV8 at cap 750 or 3000, B = HV8 at 1496; both teams on chooser rows bound to seats, programs swap
  seats per pair. Score = A's paired score, SE over pairs. Doublings x = log2(A nodes/move / B nodes/move) from
  the same games. Slope = points (score x 100 - 50) per doubling, least squares through the origin over the two
  arms (B vs itself is 50 by construction): b = sum(x y)/sum(x^2), SE = sqrt(sum(x^2 SE_y^2))/sum(x^2); also
  each arm alone (y/x).
- Expected: hidden modes have shown ~0 per doubling so far ("cutting cap cost nothing"); open mode +80-110 Elo
  per doubling (~+11-15 pts). Prior for four-dark: ~0 to +3 pts per doubling. 150 pairs SE ~2.4 pts per arm,
  slope SE ~1.7 pts per doubling.
- Route rule: slope clearly > 0, i.e. the cap-3000 arm's lower 95% bound > 0.50 (score - 1.96 SE > 0.50)
  -> "repair the current tree". Otherwise -> "flat, N7 sampled-worlds prototype".
- N15: score of HV8 vs opponent, SE over pairs, time ratio HV8 ms/move / opponent ms/move from the same games.
  Expected: vs HV5 library ~0.544 (C1w confirm); vs HV3 library ~0.55 + 0.04 = ~0.59 (HV5 vs HV3 0.550 plus
  C1w's gain, rough additivity); vs HV3 chooser both ~0.60-0.64 (HV7 chooser vs HV3 library 0.695 had the
  layout asymmetry; both-chooser removes it).

## Games (build/n5/runs/*.jsonl, one process each under cpu_lock via tests/n5/launch.py; JB unset; fallbacks 0)
- Manipulation in the games (tests/c1w/hv7_manip.py): n5b750, n5b3000, chosen_hv3 all 300 games, rows in
  chosen.txt, four distinct, same rows by seat in each pair, 89 rows used. Deal ranges checked from the rows.

### N5b (A = HV8 at alt cap, B = HV8 at 1496; both chooser; split 1)
| arm | deals | pairs | score +- SE | W/D/L games | nodes/move A / B | ms/move A / B | doublings | pts/doubling (SE) |
| cap 750 | 17600-17749 | 150 | 0.4850 +- 0.0222 | 117/57/126 | 787 / 1481 | 92.3 / 155.9 | -0.912 | +1.64 (2.43) |
| cap 3000 | 17750-17899 | 150 | 0.4867 +- 0.0233 | 114/64/122 | 2634 / 1461 | 291.7 / 158.2 | +0.850 | -1.56 (2.74) |
- Nodes/move in the games 0.53x and 1.80x (manipulation holds in play). Time ratios 0.592 and 1.844.
- Slope (least squares through the origin, both arms): +0.15 pts per doubling, SE 1.82, 95% [-3.42, +3.72]
  (~+1 Elo per doubling; open mode reference +80-110 Elo).
- Route rule: cap-3000 lower 95% = 0.441, not > 0.50 -> "flat, N7 sampled-worlds prototype".
- Both arms score slightly below 0.50 (-1.5 and -1.3 pts, each < 0.7 SE): moving the cap either way does not help;
  no sign that more nodes in this tree buy strength in four-dark.

### N15 (HV8 at 1496 vs opponent; split 1; time ratio = HV8 ms/move / opponent ms/move, same games)
| comparison | deals | pairs | score +- SE | W/D/L games | ms/move HV8 / opp | time ratio | nodes/move HV8 / opp |
| HV8 vs HV5, library both | 17900-18049 | 150 | 0.5667 +- 0.0230 | 146/48/106 | 162.0 / 142.8 | 1.134 | 1524 / 1517 |
| HV8 vs HV3, library both | 18050-18199 | 150 | 0.5417 +- 0.0272 | 140/45/115 | 158.2 / 132.0 | 1.198 | 1531 / 1941 |
| HV8 vs HV3, chooser both | 18200-18349 | 150 | 0.6333 +- 0.0247 | 168/44/88 | 162.0 / 130.9 | 1.237 | 1488 / 1851 |
- Against expectations: vs HV5 library 0.567 (expected ~0.544; C1w confirm 0.544 +- 0.014, consistent);
  vs HV3 library 0.542 (expected ~0.59; below HV8 vs HV5, but SE 0.027 and HV5 vs HV3 library was only 0.550, so
  the HV3 library yardstick is noisy at 150 pairs and not transitive-looking here); vs HV3 chooser both 0.633
  (expected 0.60-0.64). Library vs chooser gap vs HV3 = +0.092 (SE ~0.037), the same direction as HV8's known
  weakness (gain larger on the chooser's 89 rows).
- Time ratio vs HV3 > 1.20 in the chooser run (1.237): HV3 runs the base profile (cap 1930) but fewer ms/move;
  reported, no gate here.

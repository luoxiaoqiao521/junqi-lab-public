# Ticket LG1 `lg1-losses-to-weaker`: why the strongest players still lose games to much weaker ones — root causes, then patches (brief format 2)

Curriculum: stage 1 (full visibility) and stage 2 (double-open). The user asked why the old, weak algorithms still won a few games out of 200 against the new ones, whether that shows remaining problems in the new algorithm, and to find the root cause and patch it. Recorded non-wins: V5 lost 1 of 200 to v3 (deal 1, as team 0, 137 plies); V4 lost 4 of 200 to v3 (deals 1/team 0, 16/team 1, 30/team 0, 39/team 0); D1 in double-open lost 6 of 52 (package B) and 3 of 48 (package L) to the practice engine. Deal 1 as team 0 beat both V5 and V4, which points either to a lopsided deal or to a shared blind spot. Those full-visibility games used rules v1 and the 20k-node V5; the product V5 now searches 320k nodes under rules v2.

## 依据

- 原生打印 the recorded games: `build/arena/runs/final-v5-v3.jsonl`, `build/arena/runs/final-v4-v3.jsonl` CONTROLLER_PROVISIONED; the D1 receipt with its loss positions: `archive/reports/do1-belief-search.md` CONTROLLER_PROVISIONED.
- 原生打印 the current product V5 (320k nodes) and its configuration: `sim/v5_search.h`, `config/v5-search.json`; the evaluator's paired search-player matches: `tests/ev/search_match.py`.
- 原生打印 the D1 double-open harness: `tests/do1`.
- 原生打印 the forge judge and the FGR0 tactics suite to extend: `tests/forge/judge.h`, `tests/fgr0/RESULTS.md`.

## 待测

- Whether the current V5 (320k, rules v2) still loses any of the 200 games against v3 on deals 1-100 (teams swapped); regenerate them first (about 4 minutes estimated). If it loses none, the full-visibility analysis uses the recorded losses replayed under their original settings, and the receipt says so.
- Deal balance: for every deal with a non-win, the result of the champion against itself on that deal (both seatings).

## 设计选择

- For each non-win, compute and record:
  1. deal imbalance — champion-versus-champion on the same deal: if the same seating loses with equal players, the deal favours the other team (report how strongly);
  2. turning point — a deeper judge (8x the player's budget) finds the earliest move after which the result can no longer be saved, for both partners;
  3. cause class by rule, not by hand: horizon blunder (the judge's move differs and saves the game), partner elimination leading to one against two, draw clock, ending through a pending rule (R4 bomb-versus-flag, R5 bomb-versus-mine), first-mover effect, belief error (double-open: a collision whose belief was wrong at the turning point), or engine defect (nondeterminism, illegal move, timeout).
- Patches: an engine defect is fixed with a regression test in the scope of this ticket only if it lives in test or forge code; a defect in product code is reported with a reproduction for a follow-up ticket. Horizon blunders are added to the development tactics suite (never the sealed half). Deal imbalance produces a deal-fairness statistic for the whole library sample (share of deals where equal players lose one seating), and a proposal to use balanced deals in tests to remove noise.
- Old-algorithm phase-out (report only): list every place where retired algorithms (v3 variants, V4, older prototypes) still serve as opponents, sentinels, anchors or data sources, with a proposal for each.

## 小规模试验

- Not a strength gate. Unit (尺度): counts of non-wins per cause class, with replay identifiers. "明确" = every non-win has a cause class with its evidence. δ is not applicable; 预测 is limited to the regeneration cost; 停票 after step 0 only if games cannot be reproduced deterministically.

## 约束

- C14 and C15 unchanged; C20: the deeper judge and true identities are diagnostic only.
- Red line 5: double-open players receive only their Observation; red line 8: no layouts printed, replay identifiers only.
- Each run at most 60 minutes of compute; no product or core change in this ticket (product defects go to a follow-up); do not touch `tests/do2`, `tests/bl2` or `tests/tb1`.

## 做什么

0. Regenerate V5 (320k) versus v3 on deals 1-100; deal-balance runs; report once.
1. Cause analysis for every non-win (full visibility and double-open).
2. Patches as specified; deal-fairness statistic; phase-out list.
3. Format R receipt with a table of every non-win: deal, team, plies, cause class, evidence, patch or follow-up.

## 验收（预登记）

1. Every non-win has a cause class with evidence and replay identifiers.
2. Defects found in test or forge code are fixed with regression tests; product defects have reproductions.
3. Ticket Fast and full checks exit 0; on failure, write the retrospective.

## 结构变化（行为票）

- Seats: both partners' moves are examined at turning points; one-against-two endings classified. Collisions and flags: endings through pending rules are separated. Caches: none.

## 门的盲区

- The analysis explains the few games lost to weak opponents; it cannot show how the champion fares against a strong opponent (that is the forge's job).

## 范围

`tests/lg1`, `tests/verify/lg1-losses-to-weaker.py`, `docs/TICKET_LG1.md`, `docs/REPORTS/lg1-losses-to-weaker.md`, `ops/tasks/lg1-losses-to-weaker.json`.
Heavy runs via `python tools/cpu_lock.py -- <command>`, blocks of at most 20 minutes.

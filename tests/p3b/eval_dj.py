"""Paired evaluation under DeepJunqi's rules (passes on, as gen18118 was trained), DJ policies on both sides.

usage: eval_dj.py <candidate> <pairs> <seed0> <opponent> [--device cuda] [--oracle MODE] [--no-pass]
candidate / opponent: a DeepJunqi checkpoint path (played greedily) or a DJ heuristic name (strong, railguard, ...).
Each pair: DJ random layouts from seed0 + i, first seat (seed0 + i) % 4, two games with the teams swapped.
--oracle MODE narrows the candidate's view of enemy pieces to truth (tests/p3b/oracle.py; diagnostic only).
Prints one JSON line per game ({"pair", "our_team", "plies", "winner", "score"}) and a summary line, the format
tests/p3b/panel.py and tools/promote.py read.
"""
import argparse
import json
import time

import numpy as np

from junqi import judge
from junqi.agent import four_dark_policy_inputs, make_policy


def play(policies, layouts, first, allow_pass, oracle_mode, oracle_team, rng):
    g = judge.game_from_layouts(layouts, first=first, allow_pass=allow_pass, direction=1)
    plies = 0
    while not g.done:
        team = int(g.turn) % 2
        pol = policies[team]
        view, legal, steps = four_dark_policy_inputs(g, pol.history_length)
        if oracle_mode and team == oracle_team:
            import oracle
            view = oracle.narrow(view, g, oracle_mode, plies)
        obs = {k: np.asarray(v)[None] for k, v in view.items()}
        act = pol(obs, np.asarray(legal), np.array([0, len(legal)], np.int64), rng)
        g.step(int(steps[int(np.flatnonzero(np.asarray(legal) == act[0])[0])]), canonical=True)
        plies += 1
    return (int(g.winner) if g.done else -1), plies


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate")
    ap.add_argument("pairs", type=int)
    ap.add_argument("seed0", type=int)
    ap.add_argument("opponent")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--oracle", default="")
    ap.add_argument("--no-pass", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    cand = make_policy(a.candidate, a.device, greedy=True)
    opp = make_policy(a.opponent, a.device, greedy=True)
    rng = np.random.default_rng(a.seed0)
    scores, draws = [], 0
    for i in range(a.pairs):
        seed = a.seed0 + i
        layouts = judge.random_layouts(seed)
        for our_team in (0, 1):
            policies = (cand, opp) if our_team == 0 else (opp, cand)
            winner, plies = play(policies, layouts, seed % 4, not a.no_pass, a.oracle, our_team, rng)
            score = 0.5 if winner < 0 else (1.0 if winner % 2 == our_team else 0.0)
            draws += winner < 0
            scores.append(score)
            print(json.dumps(dict(pair=i, our_team=our_team, plies=plies, winner=winner, score=score)), flush=True)
    pair = [(scores[i] + scores[i + 1]) / 2 for i in range(0, len(scores), 2)]
    se = float(np.std(pair, ddof=1) / np.sqrt(len(pair))) if len(pair) > 1 else float("nan")
    print(json.dumps(dict(stage="eval_dj", candidate=a.candidate, opponent=a.opponent, oracle=a.oracle or None,
                          allow_pass=not a.no_pass, games=len(scores), score=float(np.mean(pair)), se=se, draws=draws,
                          minutes=round((time.time() - t0) / 60, 1))), flush=True)


if __name__ == "__main__":
    main()

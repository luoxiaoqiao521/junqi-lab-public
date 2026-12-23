"""Paired evaluation under DeepJunqi's rules (passes on, as gen18118 was trained), DJ policies on both sides.

usage: eval_dj.py <candidate> <pairs> <seed0> <opponent> [--device cuda] [--oracle MODE] [--no-pass] [--batch] [--layouts FILE]
candidate / opponent: a DeepJunqi checkpoint path (played greedily) or a DJ heuristic name (strong, railguard, ...).
Each pair: DJ random layouts from seed0 + i, first seat (seed0 + i) % 4, two games with the teams swapped.
--oracle MODE narrows the candidate's view of enemy pieces to truth (tests/p3b/oracle.py; diagnostic only).
Prints one JSON line per game ({"pair", "our_team", "plies", "winner", "score"}) and a summary line, the format
tests/p3b/panel.py and tools/promote.py read.
"""
import argparse
import hashlib
import json
import os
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


POOL = None  # --layouts: [N, 25] DJ seat-relative layouts (tools/layouts_dj.py); None = DJ random layouts


def deal(seed):
    """Four seat layouts for one deal: DJ random layouts, or four distinct layouts drawn from the --layouts pool with
    a generator seeded by the deal seed (same deal for every matchup that uses the same seed and pool)."""
    if POOL is None:
        return judge.random_layouts(seed)
    idx = np.random.default_rng(seed).choice(len(POOL), size=4, replace=False)
    return POOL[idx]


def play_batched(cand, opp, seed0, pairs, allow_pass, rng):
    """All pairs at once, as DeepJunqi's arena.play_leg does: one judge Batch per team assignment, one forward per
    policy per ply for every active game. Batch.reset_layouts gives game j the first seat j % 4; padding the front
    with seed0 % 4 dummy games makes the game for seed s start at seat s % 4, the same games as the sequential path.
    Returns {(pair, our_team): (winner, plies)}."""
    from junqi import Batch, NO_ACTION, SEATS
    from junqi.agent import select_rows
    pad = seed0 % SEATS
    layouts = [deal(seed0 - pad + j) for j in range(pad + pairs)]
    first = np.arange(len(layouts)) % SEATS
    history = max(cand.history_length, opp.history_length)
    out = {}
    for our_team in (0, 1):
        batch = Batch(len(layouts), allow_pass=allow_pass)
        judge.reset_layouts(batch, layouts)
        while True:
            obs = batch.observe(history_limit=history, canonical=True)
            active = obs["global"][:, 4] == 0
            if not active.any():
                break
            ids, offsets = batch.legal_actions(canonical=True)
            # canonical first-seat index = absolute first seat minus the acting seat (arena.play_leg)
            ours = (first - obs["global"][:, 11]) % 2 == our_team
            actions = np.full(len(layouts), NO_ACTION, dtype=np.int32)
            for pol, mask in ((cand, ours), (opp, ~ours)):
                rows = np.flatnonzero(active & mask)
                if rows.size:
                    o, i, f = select_rows(obs, ids, offsets, rows)
                    actions[rows] = pol(o, i, f, rng)
            batch.step(actions, canonical=True)
        res = batch.observe(history_limit=0)["global"]
        for j in range(pad, len(layouts)):
            out[(j - pad, our_team)] = (int(res[j, 5]), int(res[j, 2]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate")
    ap.add_argument("pairs", type=int)
    ap.add_argument("seed0", type=int)
    ap.add_argument("opponent")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--oracle", default="")
    ap.add_argument("--no-pass", action="store_true")
    ap.add_argument("--batch", action="store_true",
                    help="play all pairs in one judge batch (batched forwards; the panel uses this so it does not starve training)")
    ap.add_argument("--layouts", default="", help="human layout JSON (data/derived/layouts-dj/*.json); default DJ random layouts")
    ap.add_argument("--precision", default="fp32", help="bf16 is about 3 times faster on the GPU; both sides always use the same")
    a = ap.parse_args()
    layout_id = "random"  # written on every game row; tools/promote.py accepts only the held-out human pool
    if a.layouts:
        global POOL
        layout_id = hashlib.sha256(open(a.layouts, "rb").read()).hexdigest()[:12]
        POOL = np.asarray(json.load(open(a.layouts, encoding="utf-8"))["layouts"], dtype=np.uint8)
    if os.environ.get("OMP_NUM_THREADS"):  # this torch build ignores the variable (measured: ~8 cores per process)
        import torch
        torch.set_num_threads(int(os.environ["OMP_NUM_THREADS"]))
    t0 = time.time()
    if a.precision == "fp32":
        cand = make_policy(a.candidate, a.device, greedy=True)
        opp = make_policy(a.opponent, a.device, greedy=True)
    else:
        from junqi.agent import CheckpointPolicy
        cand = CheckpointPolicy(a.candidate, a.device, True, precision=a.precision)
        opp = CheckpointPolicy(a.opponent, a.device, True, precision=a.precision)
    rng = np.random.default_rng(a.seed0)
    scores, draws = [], 0
    if a.batch and a.oracle:
        raise SystemExit("--batch does not support --oracle")
    batched = play_batched(cand, opp, a.seed0, a.pairs, not a.no_pass, rng) if a.batch else None
    for i in range(a.pairs):
        seed = a.seed0 + i
        layouts = deal(seed)
        for our_team in (0, 1):
            policies = (cand, opp) if our_team == 0 else (opp, cand)
            if batched is not None:
                winner, plies = batched[(i, our_team)]
            else:
                winner, plies = play(policies, layouts, seed % 4, not a.no_pass, a.oracle, our_team, rng)
            score = 0.5 if winner < 0 else (1.0 if winner % 2 == our_team else 0.0)
            draws += winner < 0
            scores.append(score)
            print(json.dumps(dict(pair=i, our_team=our_team, plies=plies, winner=winner, score=score,
                                  layouts=layout_id)), flush=True)
    pair = [(scores[i] + scores[i + 1]) / 2 for i in range(0, len(scores), 2)]
    se = float(np.std(pair, ddof=1) / np.sqrt(len(pair))) if len(pair) > 1 else float("nan")
    print(json.dumps(dict(stage="eval_dj", candidate=a.candidate, opponent=a.opponent, oracle=a.oracle or None,
                          allow_pass=not a.no_pass, precision=a.precision, games=len(scores), score=float(np.mean(pair)), se=se, draws=draws,
                          minutes=round((time.time() - t0) / 60, 1))), flush=True)


if __name__ == "__main__":
    main()

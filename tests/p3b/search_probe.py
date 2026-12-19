"""Position-level price of DeepJunqi search over the same net played greedily (A5, plan ops/plans/a5-probe.json).

usage: search_probe.py <dj_ckpt> <out.jsonl> <seed0> <games> [--every K] [--device cpu] [--candidates 4 --depth 16]
For each self-play game (net greedy at all four seats, DJ random layouts, seed0 + i) the probe takes every K-th
decision from ply 8 on, asks DJ's SearchPolicy (rule-sampled worlds; our play-time information only) for its move,
and where it differs from the net's first choice scores both moves the way DJ's own position probes do: force the
move, then all four seats play the net's first choice on the TRUE layouts to the end (truth is used only to score,
never to choose). One JSON row per searched decision: changed, outcome_search, outcome_net (mover's team: +1/0/-1).
"""
import argparse
import json
import time

import numpy as np

from junqi import judge
from junqi.agent import CheckpointPolicy, four_dark_policy_inputs
from junqi.search import SearchPolicy, information_state

MAX_PLIES = 1000


RNG = np.random.default_rng(0)  # the policy runs at temperature 0, so this stream never changes a move


def net_move(policy, g):
    view, mids, jids = four_dark_policy_inputs(g, policy.history_length)
    obs = {k: np.asarray(v)[None] for k, v in view.items()}
    act = policy(obs, np.asarray(mids, np.int32), np.array([0, len(mids)], np.int64), RNG)
    return int(jids[int(np.flatnonzero(np.asarray(mids) == act[0])[0])])


def replay(layouts, first, actions):
    g = judge.game_from_layouts(layouts, first=first, direction=1)
    for a in actions:
        g.step(a, canonical=True)
    return g


def rollout_outcomes(policy, layouts, first, jobs):
    """jobs: (actions_before, forced_move, team). Force each move, then the net's first choice at every seat on the
    true layouts to the end, all games stepped together so the net runs one batched forward per ply."""
    games = []
    for actions, forced, _ in jobs:
        g = replay(layouts, first, actions)
        g.step(forced, canonical=True)
        games.append([g, len(actions) + 1])
    while True:
        live = [x for x in games if not x[0].done and x[1] < MAX_PLIES]
        if not live:
            break
        views, mids_l, jids_l = [], [], []
        for g, _ in live:
            v, m, j = four_dark_policy_inputs(g, policy.history_length)
            views.append(v); mids_l.append(np.asarray(m, np.int32)); jids_l.append(j)
        obs = {k: np.stack([np.asarray(v[k]) for v in views]) for k in views[0]}
        offsets = np.concatenate([[0], np.cumsum([len(m) for m in mids_l])]).astype(np.int64)
        acts = policy(obs, np.concatenate(mids_l), offsets, RNG)
        for (x, m, j, act) in zip(live, mids_l, jids_l, acts):
            x[0].step(int(j[int(np.flatnonzero(m == act)[0])]), canonical=True)
            x[1] += 1
    out = []
    for (g, _), (_, _, team) in zip(games, jobs):
        out.append(0 if not g.done or int(g.winner) < 0 else (1 if int(g.winner) == team else -1))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ckpt")
    ap.add_argument("out")
    ap.add_argument("seed0", type=int)
    ap.add_argument("games", type=int)
    ap.add_argument("--every", type=int, default=12)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--candidates", type=int, default=4)
    ap.add_argument("--depth", type=int, default=16)
    ap.add_argument("--rollouts", type=int, default=64)
    ap.add_argument("--precision", default="fp32")
    a = ap.parse_args()
    policy = CheckpointPolicy(a.ckpt, a.device, temperature=0.0, precision=a.precision)
    search = SearchPolicy(policy, rollouts=a.rollouts, worlds=16, max_candidates=a.candidates, prior_floor=0.01,
                          depth=a.depth, greedy=True)
    out = open(a.out, "a", encoding="utf-8")
    for gi in range(a.games):
        seed = a.seed0 + gi
        layouts = judge.random_layouts(seed)
        first = seed % 4
        g = judge.game_from_layouts(layouts, first=first, direction=1)
        actions = []
        rng = np.random.default_rng(seed)
        rows, jobs, pending = [], [], []
        while not g.done and len(actions) < MAX_PLIES:
            ply = len(actions)
            net = net_move(policy, g)
            if ply >= 8 and ply % a.every == 0:
                t0 = time.time()
                chosen = search.choose(information_state(g, policy.history_length), rng)
                row = dict(seed=seed, ply=ply, seat=int(g.turn), changed=chosen != net, search_s=round(time.time() - t0, 2))
                if chosen != net:
                    team = int(g.turn) % 2
                    pending.append((row, len(jobs)))
                    jobs += [(list(actions), chosen, team), (list(actions), net, team)]
                rows.append(row)
            g.step(net, canonical=True)
            actions.append(net)
        if jobs:  # score every changed decision of this game in one batched rollout
            res = rollout_outcomes(policy, layouts, first, jobs)
            for row, k in pending:
                row["outcome_search"], row["outcome_net"] = res[k], res[k + 1]
        for row in rows:
            out.write(json.dumps(row) + "\n")
        out.flush()


if __name__ == "__main__":
    main()

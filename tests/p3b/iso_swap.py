"""P3B isolation (red line 5): swap hidden truth, keep everything public the same -> the mover's observation and our
net's output must be bit-identical. Run with build/venv-train python (torch-directml env) from the repo root.

  iso_swap.py <model.pt> <games> <seed0> [plies]

For each game: random DJ layouts, our net plays every seat greedily for up to <plies> plies. Afterwards, for each seat
T, two of T's pieces that never moved and were never attacked (both movable, non-bomb, different ranks) are swapped in
the initial layout. The same move sequence is replayed in the swapped world (legal: the swapped pieces never acted or
were touched). At every ply whose mover is not T (opponents and T's partner, who cannot see T's pieces in four-dark),
all observation arrays and the net's logits are compared. Prints one JSON line per game and a summary; exit 1 on any
difference.
"""
import json
import sys

import numpy as np
import torch

sys.path.insert(0, "D:/junqi-lab/tests/p3b")
import eval_vs as E  # noqa: E402
from junqi import judge  # noqa: E402
import junqi_four_dark as jf  # noqa: E402
from junqi.agent import four_dark_policy_inputs  # noqa: E402

MOVABLE = set(range(9))  # DJ kinds 0..8 = engineer..marshal (mine 9, bomb 10, flag 11 excluded)


def logits_of(net, g):
    view, acts, _ = four_dark_policy_inputs(g, net.history_length)
    cpu = {}
    for k in E.KEYS:
        x = np.asarray(view[k])[None]
        if x.dtype in (np.uint16, np.int16, np.int32):
            x = x.astype(np.int64)
        cpu[k] = torch.from_numpy(x)
    obs = {"_board": E.B.board_features(cpu), "global": cpu["global"].float(),
           "capture_counts": torch.from_numpy(np.asarray(view["capture_counts"])[None]), "history": cpu["history"]}
    legal = torch.from_numpy(np.asarray(acts, np.int64)[None])
    with torch.no_grad():
        lg, _ = net(obs, legal, return_outcome_logits=True)
    return view, np.asarray(acts), lg.numpy()


def main():
    path, games, seed0 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    plies_max = int(sys.argv[4]) if len(sys.argv) > 4 else 160
    torch.set_num_threads(2)
    net = E.load_net(path)
    cells = jf.board()["deployment_cells"]
    total_cmp = bad = swaps = ctrl_cmp = ctrl_diff = 0
    for gi in range(games):
        seed = seed0 + gi
        layouts = [list(x) for x in judge.random_layouts(seed)]
        first = seed % 4
        g = judge.game_from_layouts(layouts, first=first, direction=1)
        moves, touched = [], set()
        while not g.done and len(moves) < plies_max:
            a = E.ours_move(net, g)
            g.step(a, canonical=True)
            h = g.observe(history_limit=1)["history"][-1]
            src, dst = int(h[1]), int(h[2])
            moves.append((src, dst))
            touched.update((src, dst))
        rec = dict(game=seed, plies=len(moves), swaps=[], compared=0, diffs=0, control=0, control_diffs=0)
        for t in range(4):
            cand = [(i, c) for i, c in enumerate(cells[t]) if c not in touched and layouts[t][i] in MOVABLE]
            pair = next(((x, y) for x in cand for y in cand if layouts[t][x[0]] < layouts[t][y[0]]), None)
            if pair is None:
                continue
            (i, _), (j, _) = pair
            alt = [list(x) for x in layouts]
            alt[t][i], alt[t][j] = alt[t][j], alt[t][i]
            g1 = judge.game_from_layouts(layouts, first=first, direction=1)
            g2 = judge.game_from_layouts(alt, first=first, direction=1)
            swaps += 1
            rec["swaps"].append(t)
            for src, dst in moves:
                if int(g1.turn) != t:
                    v1, a1, l1 = logits_of(net, g1)
                    v2, a2, l2 = logits_of(net, g2)
                    same = all(np.array_equal(np.asarray(v1[k]), np.asarray(v2[k])) for k in v1) and \
                        np.array_equal(a1, a2) and np.array_equal(l1, l2)
                    rec["compared"] += 1
                    rec["diffs"] += not same
                else:  # positive control: the swapped seat sees its own pieces, so its view must differ
                    v1, _, _ = logits_of(net, g1)
                    v2, _, _ = logits_of(net, g2)
                    rec["control"] += 1
                    rec["control_diffs"] += not all(np.array_equal(np.asarray(v1[k]), np.asarray(v2[k])) for k in v1)
                aid = jf.action_id(src, dst)
                g1.step(aid)
                g2.step(aid)
        total_cmp += rec["compared"]
        bad += rec["diffs"]
        ctrl_cmp += rec["control"]
        ctrl_diff += rec["control_diffs"]
        print(json.dumps(rec), flush=True)
    print(json.dumps(dict(stage="iso_swap", model=path, games=games, swaps=swaps, compared=total_cmp, differences=bad,
                     control=ctrl_cmp, control_differences=ctrl_diff)),
          flush=True)
    sys.exit(1 if bad or not total_cmp or ctrl_diff < ctrl_cmp else 0)


if __name__ == "__main__":
    main()

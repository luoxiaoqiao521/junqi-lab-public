"""P3B-0C evaluation: our AtaraxosMoveNet checkpoint (greedy, CPU) vs a DeepJunqi heuristic (default 'strong') in the
DeepJunqi referee. Each pair = one random layout set (judge.random_layouts(seed)) played twice with teams swapped.
Score = wins + draws/2 from our side. Prints one JSON line per pair and a summary line.

  eval_vs.py <model.pt> <pairs> <seed0> [opp|model:<other.pt>] [max_plies]
"""
import json
import os
import sys
import time

import numpy as np
import torch

sys.path.insert(0, "D:/junqi-lab/tests/p3b")
import bench0b as B  # noqa: E402
from junqi import judge  # noqa: E402
from junqi.agent import four_dark_policy_inputs, make_policy  # noqa: E402

KEYS = ["cells", "history", "global", "piece_support", "capture_counts", "remaining_inventory"]


def load_net(path):
    ck = torch.load(path, map_location="cpu")
    net = B.AtaraxosMoveNet(**ck["config"])
    net.load_state_dict(ck["state"], strict=False)
    net.phase_scale = net.phase_scale.float()
    B.use_cpu_features(net)
    return net.eval()


ORACLE = os.environ.get("JUNQI_ORACLE", "")  # gap-map diagnostic for the candidate side only (tests/p3b/oracle.py)


def ours_move(net, g, oracle_mode=""):
    view, acts, jids = four_dark_policy_inputs(g, net.history_length)
    if oracle_mode:
        import oracle
        view = oracle.narrow(view, g, oracle_mode, int(g.ply))
    cpu = {}
    for k in KEYS:
        x = np.asarray(view[k])[None]
        if x.dtype in (np.uint16, np.int16, np.int32):
            x = x.astype(np.int64)
        cpu[k] = torch.from_numpy(x)
    obs = {"_board": B.board_features(cpu), "global": cpu["global"].float(),
           "capture_counts": torch.from_numpy(np.asarray(view["capture_counts"])[None]), "history": cpu["history"]}
    legal = torch.from_numpy(np.asarray(acts, np.int64)[None])
    with torch.no_grad():
        logits, _ = net(obs, legal, return_outcome_logits=True)
    return int(jids[int(logits.argmax(-1))])


def opp_move(pol, g, rng):
    view, mids, jids = four_dark_policy_inputs(g, pol.history_length)
    obs = {k: np.asarray(v)[None] for k, v in view.items()}
    act = pol(obs, np.asarray(mids, np.int32), np.array([0, len(mids)], np.int64), rng)
    return int(jids[int(np.flatnonzero(np.asarray(mids) == act[0])[0])])


def main():
    path, pairs, seed0 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    opp = sys.argv[4] if len(sys.argv) > 4 else "strong"
    max_plies = int(sys.argv[5]) if len(sys.argv) > 5 else 2000
    torch.set_num_threads(2)
    net = load_net(path)
    if opp.startswith("model:"):  # another checkpoint of ours (greedy)
        other = load_net(opp[6:])
        pol = None
    else:
        pol = make_policy(opp, "cpu", greedy=opp.endswith(".pt"))  # a DJ checkpoint plays greedy (as in P0b)
    rng = np.random.default_rng(seed0)
    total = n = draws = 0
    t0 = time.time()
    for i in range(pairs):
        layouts = judge.random_layouts(seed0 + i)
        for our_team in (0, 1):
            g = judge.game_from_layouts(layouts, first=int((seed0 + i) % 4), direction=1)
            plies = 0
            while not g.done and plies < max_plies:
                mover = int(g.turn)
                if mover % 2 == our_team:
                    a = ours_move(net, g, ORACLE)
                else:
                    a = ours_move(other, g) if pol is None else opp_move(pol, g, rng)
                g.step(a, canonical=True)
                plies += 1
            w = int(g.winner) if g.done else -1
            s = 0.5 if w < 0 else float(w == our_team)
            total += s; n += 1; draws += w < 0
            print(json.dumps(dict(pair=i, our_team=our_team, plies=plies, winner=w, score=s)), flush=True)
    print(json.dumps(dict(stage="P3B-0C eval", model=path, opp=opp, games=n, score=round(total / n, 4),
                          se=round(float(np.sqrt(max(total / n * (1 - total / n), 1e-9) / n)), 4), draws=draws,
                          minutes=round((time.time() - t0) / 60, 1))), flush=True)


if __name__ == "__main__":
    main()

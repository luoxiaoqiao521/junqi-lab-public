"""Swap-truth isolation test for a DeepJunqi checkpoint policy (greedy) on the DJ observation path; same procedure as
tests/p3b/iso_swap.py (which tests our own nets). usage: iso_swap_dj.py <dj.pt> <games> <seed0> [plies]"""
import sys

import numpy as np
import torch

sys.path.insert(0, "D:/junqi-lab/tests/p3b")
import iso_swap as I  # noqa: E402
from junqi.agent import four_dark_policy_inputs, make_policy  # noqa: E402

POL = None


def logits_of(_net, g):
    view, mids, _ = four_dark_policy_inputs(g, POL.history_length)
    obs = {k: np.asarray(v)[None] for k, v in view.items()}
    _, logits, _ = POL.predict(obs, np.asarray(mids, np.int32), np.array([0, len(mids)], np.int64))
    return view, np.asarray(mids), np.asarray(logits)


def ours_move(_net, g):
    view, mids, jids = four_dark_policy_inputs(g, POL.history_length)
    obs = {k: np.asarray(v)[None] for k, v in view.items()}
    act = POL(obs, np.asarray(mids, np.int32), np.array([0, len(mids)], np.int64), np.random.default_rng(0))
    return int(jids[int(np.flatnonzero(np.asarray(mids) == act[0])[0])])


if __name__ == "__main__":
    torch.set_num_threads(2)
    POL = make_policy(sys.argv[1], "cpu", greedy=True)
    I.logits_of = logits_of
    I.E.ours_move = ours_move
    I.E.load_net = lambda path: None
    I.main()

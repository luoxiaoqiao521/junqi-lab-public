"""Speed of the parts that were rewritten, against the old code on the same input.

usage: build/venv-rocm/Scripts/python.exe tools/bench.py [--check] [--gpu]      (JUNQI_DJ = trainer checkout, default D:/junqi-dj)
Old code: tests/reference_worlds.py of the trainer (the Python versions, kept as the oracle of its equality tests). Positions: human games.
--check exits 1 if a part is below its target. --gpu adds one-by-one search against merged search (needs a free GPU to mean anything).
The network itself is not in this list: at 4,800 positions/s the RX 7800 XT does about 19 of its measured 35-50 TFLOPS, so no code can
make a full-size network evaluation more than about twice as fast. Search gets faster only by merging, or by asking the network less often.
"""
import argparse
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DJ = os.environ.get("JUNQI_DJ", "D:/junqi-dj")
DATA = Path(os.environ.get("JUNQI_MAIN", str(ROOT))) / "data/derived/human-dj/games.npz"
sys.path[:0] = [DJ, DJ + "/src", DJ + "/build", DJ + "/tests"]


def positions(count, seed=7):
    from junqi import judge
    z = np.load(DATA)
    length, first, layouts, actions = z["lengths"], z["first"], z["layouts"], z["actions"]
    start, rng = np.r_[0, np.cumsum(length)], np.random.default_rng(seed)
    out = []
    while len(out) < count:
        i = int(rng.integers(len(first)))
        ply = int(rng.integers(20, max(21, length[i] - 5)))
        g = judge.replay(layouts=layouts[i], first=int(first[i]), actions=actions[start[i]:start[i] + ply], direction=-1, allow_pass=True)
        if not g.done:
            out.append(g)
    return out


def clock(f, items):
    t = time.perf_counter()
    out = [f(x) for x in items]
    return (time.perf_counter() - t) / len(items), out


def old_worlds(state, count, rng):
    import reference_worlds as old
    start, games = old._initial_assignment(old.build_constraints(state)), []
    for _ in range(4 * count):
        if len(games) == count:
            break
        layouts = old._sample_layout(start, rng, None)
        game = None if layouts is None else old.replay_world(state, layouts)
        if game is not None:
            games.append(game)
    return games


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--gpu", action="store_true")
    a = ap.parse_args()
    import reference_worlds as old
    from junqi import search as new
    games, rng = positions(40), np.random.default_rng(1)
    rows = []
    t0, states = clock(lambda g: old.information_state(g, 256), games)
    rows.append(("what a player has seen", t0, clock(lambda g: new.information_state(g, 256), games)[0], 10))
    rows.append(("what follows from it for each hidden piece", clock(old.build_constraints, states)[0], clock(new.build_constraints, states)[0], 15))
    t0 = clock(lambda s: old_worlds(s, 16, rng), states)[0]
    rows.append(("16 possible boards", t0, clock(lambda s: new.sample_worlds(s, 16, rng), states)[0], 15))
    t1, got = clock(lambda s: len(new.sample_worlds(s, 4096, rng).games), states[:12])
    rows.append(("one possible board, drawn in bulk", t0 / 16, t1 * 12 / max(1, sum(got)), 100))
    if a.gpu:
        from junqi.agent import CheckpointPolicy
        from junqi.concurrent_search import search_many
        main_ = Path(os.environ.get("JUNQI_MAIN", str(ROOT)))
        net = CheckpointPolicy(str(main_ / "build/djtrain/djh1/checkpoint_0014.pt"), "cuda", True, temperature=0.0, precision="bf16")
        s = new.SearchPolicy(net, depth=24, max_candidates=8, prior_floor=0.01, worlds=8, rollouts=64, greedy=True)
        s.distribution(states[0], rng)
        one = clock(lambda x: s.distribution(x, rng), states[:16])[0]
        t = time.perf_counter()
        search_many(s, states * 2, [np.random.default_rng(i) for i in range(2 * len(states))], workers=48)
        rows.append(("one search (24 plies, 64 lines)", one, (time.perf_counter() - t) / (2 * len(states)), 1.5))
    bad = 0
    for name, before, after, target in rows:
        ok = before / after >= target
        bad += not ok
        print(f"{name:45s} {before * 1e3:9.3f} -> {after * 1e3:8.4f} ms   {before / after:6.1f} x   target {target} x{'' if ok else '   BELOW TARGET'}")
    return int(a.check and bad > 0)


if __name__ == "__main__":
    sys.exit(main())

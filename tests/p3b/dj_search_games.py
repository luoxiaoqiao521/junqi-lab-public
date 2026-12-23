"""DeepJunqi's own search, exactly as they play it, on our network against the same network without search: whole games.

usage: dj_search_games.py run [--deals 100] [--minutes 100] | pilot | report | selftest        (run: resumable; register row DJ-design-first)
(PYTHONPATH and JUNQI_DJ = D:/junqi-dj, the two TORCH_ variables of docs/findings/hardware.md)
Settings from docs/four-dark-search.md upstream: 8 plies, 64 rollouts, at most 16 boards (8 with 8 candidates), at most 8 candidates, prior floor
0.01, network KL 0.05, magnet KL 0.002, belief v4, top move played. All games search at once; network and belief calls are merged
(junqi.concurrent_search). Every deal of human-eval.json (layouts outside the library) twice with the teams swapped, seeds 190000+.
Fixed before the run: gain shown if the score is at least 1.645 SE above 0.5. 100 deals see about +0.06 (+40 Elo); less than that stays open.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path("D:/junqi-lab")
os.environ.setdefault("JUNQI_DJ", "D:/junqi-dj")
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/p3b")]
import search_match as M  # noqa: E402  (searches all games at once)

CK, V4 = str(ROOT / "build/djtrain/djh1/checkpoint_0014.pt"), str(ROOT / "build/quarantine/deepjunqi/weights/junqi-belief-v4-best.pt")
LOG, OUT, SEED = ROOT / "build/mainline/dj-search-games.jsonl", ROOT / "build/mainline/dj-search-games.json", 190000
SETTINGS = dict(rollouts=64, worlds=16, depth=8, max_candidates=8, prior_floor=0.01, network_kl=0.05, magnet_kl=0.002, greedy=True)


class DeepJunqiSearch:
    def __init__(self, net, belief):
        from junqi.concurrent_search import SharedPolicy
        from junqi.search import BeliefSampler
        self.shared = SharedPolicy(net)
        self.belief = self.shared.merge_belief(belief) if isinstance(belief, BeliefSampler) else belief

    def choose(self, state, rng):
        from junqi.search import SearchPolicy
        return SearchPolicy(self.shared, belief=self.belief, **SETTINGS).choose(state, rng)  # one object per move: nothing is shared between threads


def report():
    r = {}
    for x in map(json.loads, open(LOG, encoding="utf-8")):
        r[x["seed"], x["team"]] = x
    pair = np.array([(r[s, 0]["score"] + r[s, 1]["score"]) / 2 for s in sorted({s for s, _ in r}) if (s, 0) in r and (s, 1) in r])
    if len(pair) < 2:
        return print(len(r), "games, no two finished pairs yet")
    m, se = float(pair.mean()), float(pair.std(ddof=1) / len(pair) ** 0.5)
    out = dict(player="djh1 + DeepJunqi search, belief v4", opponent="djh1 without search", settings=SETTINGS, layouts="human-eval.json", pairs=len(pair), score=round(m, 4), se=round(se, 4),
               shown=bool(m - 1.645 * se > 0.5), seconds_per_game=round(float(np.mean([x["player_seconds"] for x in r.values()])), 1))
    from safe_file import write_json
    write_json(OUT, out)
    print(json.dumps(out, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("run", "pilot", "report", "selftest"))
    ap.add_argument("--deals", type=int, default=100)
    ap.add_argument("--minutes", type=float, default=100)
    a = ap.parse_args()
    if a.mode == "report":
        return report()
    if a.mode == "selftest":
        from junqi.search import sample_worlds
        import tempfile
        net, f = M.StandIn(), Path(tempfile.mkdtemp()) / "x.jsonl"
        one = DeepJunqiSearch(net, sample_worlds)
        one.shared = None                                             # the same player, searching one game after the other
        one.choose = lambda s, rng: __import__("junqi.search", fromlist=["x"]).SearchPolicy(net, belief=sample_worlds, **SETTINGS).choose(s, rng)
        with open(f, "w", encoding="utf-8") as log:
            for tag, who in (("one", one), ("merged", DeepJunqiSearch(net, sample_worlds))):
                M.play(net, net, who, [(s, t) for s in (190990, 190991) for t in (0, 1)], log, tag)
        g = {}
        for x in map(json.loads, open(f, encoding="utf-8")):
            g.setdefault(x["tag"], {})[x["seed"], x["team"]] = (x["score"], x["plies"])
        assert len(g["one"]) == 4 and g["one"] == g["merged"], g
        return print("selftest ok: four whole games identical, searched one by one and merged", g["merged"])
    from junqi.agent import CheckpointPolicy
    from junqi.search import BeliefSampler
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # no idle sleep while running
    net = CheckpointPolicy(CK, "cuda", True, temperature=0.0, precision="bf16")
    who, t0 = DeepJunqiSearch(net, BeliefSampler.load(V4, "cuda", precision="bf16")), time.time()
    if a.mode == "pilot":                                             # one deal, own file: does it run, and how fast
        with open(LOG.with_suffix(".pilot.jsonl"), "w", encoding="utf-8") as log:
            M.play(net, net, who, [(SEED + 999, 0), (SEED + 999, 1)], log, "pilot")
        print(open(LOG.with_suffix(".pilot.jsonl"), encoding="utf-8").read())
        return print(f"{time.time() - t0:.0f} s for 2 games; {who.shared.batches} merged calls, {who.shared.rows / max(1, who.shared.batches):.0f} rows each")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    done = {(x["seed"], x["team"]) for x in map(json.loads, open(LOG, encoding="utf-8"))} if LOG.exists() else set()
    todo = [(s, t) for s in range(SEED, SEED + a.deals) for t in (0, 1) if (s, t) not in done]
    with open(LOG, "a", encoding="utf-8") as log:
        for lo in range(0, len(todo), 50):                            # a block is finished before the next one starts, so a stop loses at most one
            if time.time() - t0 > 60 * a.minutes:
                break
            M.play(net, net, who, todo[lo:lo + 50], log, "search")
            print(f"{lo + len(todo[lo:lo + 50])} of {len(todo)} games, {time.time() - t0:.0f} s", flush=True)
    report()


if __name__ == "__main__":
    main()

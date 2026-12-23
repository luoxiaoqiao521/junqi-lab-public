"""Two searching players that differ only in how they guess the hidden pieces: whole games against each other (LAYOUT-library-matching).
A: library matching with the expectation check (library_match.py). B: belief v4, as today. Same network, same search, same time per search.

usage: duel.py run OUT.jsonl [--deals 100] [--people CK] [--unknown]    resumable; each deal twice with the teams swapped
       duel.py report OUT.jsonl | selftest
All four seats play layouts of the library; both players know that everybody does (--unknown: A is not told, and the enemy of A plays layouts of no library).
--people: the model of how the opponent moves; default the network itself, because here the opponent IS that network. For real people it is human.pt.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/p3b")]
import search_match as M  # noqa: E402
from dj_search_games import SETTINGS, V4  # noqa: E402

NET, SEED = ROOT / "data/derived/n1223/move.pt", 240000
FILES = ROOT / "data/derived/layouts-dj"


def read(name):
    return np.unique(np.asarray(json.load(open(FILES / f"{name}.json", encoding="utf-8"))["layouts"], np.uint8), axis=0)


def deal(seed, team, lib, foreign):
    """Layouts of the four seats; foreign: the enemies of A take theirs from outside the library."""
    r = np.random.default_rng([seed, 7])
    x = lib[r.choice(len(lib), 4, replace=False)].copy()
    if foreign is not None:
        x[[1 - team, 3 - team]] = foreign[r.choice(len(foreign), 2, replace=False)]
    return x


class Searcher:
    def __init__(self, shared, guess):
        self.shared, self.guess = shared, guess

    def choose(self, state, rng):
        from junqi.search import SearchPolicy
        return SearchPolicy(self.shared, belief=self.guess, **SETTINGS).choose(state, rng)


def play(shared, players, jobs, table, done, parallel=96, workers=96):
    """jobs (seed, team of A); players (A, B). All searches of all games run side by side. done(seed, team, score of A, moves) after each game."""
    from junqi import SEATS, judge
    from junqi.search import information_state
    todo, live = list(jobs)[::-1], []
    while todo or live:
        while todo and len(live) < parallel:
            s, t = todo.pop()
            live.append([s, t, judge.game_from_layouts(table(s, t), first=s % SEATS, allow_pass=True, direction=1), 0])
        ask = [lambda g=g, st=information_state(g[2], 256): players[int(g[2].turn) % 2 != g[1]].choose(st, np.random.default_rng((g[0], g[1], g[3]))) for g in live]
        for g, m in zip(live, shared.run(ask, workers)):
            g[2].step(int(m), canonical=True)
            g[3] += 1
        for g in [g for g in live if g[2].done]:
            w = int(g[2].winner)
            done(g[0], g[1], .5 if w < 0 else float(w % 2 == g[1]), g[3])
            live.remove(g)


def report(f):
    r = {(x["seed"], x["team"]): x["score"] for x in map(json.loads, open(f, encoding="utf-8"))}
    p = np.array([(r[s, 0] + r[s, 1]) / 2 for s in sorted({s for s, _ in r}) if (s, 0) in r and (s, 1) in r])
    if len(p) < 2:
        return print(len(r), "games")
    m, se = float(p.mean()), float(p.std(ddof=1) / len(p) ** .5)
    out = dict(player="search on library matching with the expectation check", opponent="the same search on belief v4", deals=len(p), games=len(r), score=round(m, 4), se=round(se, 4),
               shown=bool(m - 1.645 * se > .5))
    print(json.dumps(out))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("run", "report", "selftest"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--deals", type=int, default=100)
    ap.add_argument("--people", default=str(NET))
    ap.add_argument("--unknown", action="store_true")
    a = ap.parse_args()
    if a.mode == "report":
        return report(a.file)
    from junqi.concurrent_search import SharedPolicy
    from library_match import Beside, LibraryMatch
    lib = read("human-train")
    if a.mode == "selftest":
        from junqi.search import sample_worlds
        shared = SharedPolicy(M.StandIn())
        A, B, got = Searcher(shared, LibraryMatch(Beside(shared, M.StandIn()), lib, belief=sample_worlds, known=True)), Searcher(shared, sample_worlds), []
        t0 = time.time()
        play(shared, (A, B), [(SEED + 990, 0), (SEED + 991, 1)], lambda s, t: deal(s, t, lib, None), lambda *x: got.append(x))
        assert {x[:2] for x in got} == {(SEED + 990, 0), (SEED + 991, 1)} and all(x[2] in (0, .5, 1) for x in got)
        assert (deal(5, 0, lib, lib[:1000])[[0, 2]] == deal(5, 0, lib, None)[[0, 2]]).all()
        return print("selftest ok", got, round(time.time() - t0), "s")
    import human_moves as HM
    from junqi.search import BeliefSampler
    t0, f = time.time(), Path(a.file)
    net = HM.load(NET, "cuda")
    shared = SharedPolicy(net)
    people = Beside(shared, net if Path(a.people) == NET else HM.load(a.people, "cuda"))
    v4 = shared.merge_belief(BeliefSampler.load(V4, "cuda", precision="bf16"))
    foreign = read("human-eval-clean") if a.unknown else None
    match = LibraryMatch(people, lib, belief=v4, known=not a.unknown)
    old = {(x["seed"], x["team"]) for x in map(json.loads, open(f, encoding="utf-8"))} if f.exists() else set()
    jobs = [(s, t) for s in range(SEED, SEED + a.deals) for t in (0, 1) if (s, t) not in old]
    with open(f, "a", encoding="utf-8") as log:
        def done(s, t, x, n):
            log.write(json.dumps(dict(seed=s, team=t, score=x, plies=n, seconds=round(time.time() - t0))) + "\n")
            log.flush()
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # no idle sleep while running
        play(shared, (Searcher(shared, match), Searcher(shared, v4)), jobs, lambda s, t: deal(s, t, lib, foreign), done)   # one stream: a finished game makes room for the next
    print("network calls", shared.batches, "rows", shared.rows, "| people model rows", people.twin.rows, "|", round(time.time() - t0), "s")
    report(f)


if __name__ == "__main__":
    main()

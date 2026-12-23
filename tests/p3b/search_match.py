"""Full games for a searching player, steps 5 and 6 of tools/next_steps.py. Resumable: every finished game is one line in the log.

usage: search_match.py screen <module:factory> [--deals 150] | games <module:factory> --user-agreed WORDS [--deals 450]      writes build/mainline/{screen,games}.json
       search_match.py selftest                      a stand-in network against itself: every game alike, one by one and merged, score 0.5 (seconds, CPU)
player: factory() -> object with choose(state, rng) -> canonical action (interface of mainline_check.py). If it has `shared`, a
junqi.concurrent_search.SharedPolicy that its searches use, all games search at once and their network calls are merged. It plays both seats of its team,
each seat from its own information only. Opponents play the network's top move. Deals: human-eval.json, seeds 130000+ (screen) and
131000+ (games), dealt as in eval_dj.py; every deal twice with the teams swapped.
screen  the player vs the base.
games   the player vs the base, gen18118 and gen11916; gain = mean over the three of how much better it does than the base, same deals.
"""
import argparse
import ctypes
import importlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "tools"), *(os.environ.get("JUNQI_DJ", "D:/junqi-dj") + x for x in ("", "/src", "/build"))]
OUT, SEED = ROOT / "build/mainline", dict(screen=130000, games=131000)
BASE = str(ROOT / "build/djtrain/djh1/checkpoint_0014.pt")
OUTSIDE = dict(gen18118=str(ROOT / "build/quarantine/deepjunqi/weights/junqi-policy-gen18118-obs256.pt"),
               gen11916=str(ROOT / "build/quarantine/deepjunqi/weights-dl/junqi-policy-gen11916-obs256.pt"))


def deal(seed):
    global POOL
    if "POOL" not in globals():
        POOL = np.asarray(json.load(open(ROOT / "data/derived/layouts-dj/human-eval.json", encoding="utf-8"))["layouts"], np.uint8)
    return POOL[np.random.default_rng(seed).choice(len(POOL), size=4, replace=False)]


class StandIn:
    """Moves by a fixed rule that depends only on what the seat sees; replaces the network in the selftest."""
    name, history_length = "stand-in", 8

    def predict(self, obs, ids, off):
        from junqi.agent import fit_history, pad_legal
        obs, pad = fit_history(obs, self.history_length), pad_legal(ids, off)
        seen = (obs["cells"].astype(np.int64) * np.arange(1, 9)).sum((1, 2)) * 31 + obs["piece_support"].astype(np.int64).sum(1)
        score = np.where(pad >= 0, np.sin(pad * .37 + seen[:, None] % 1009), -np.inf)
        return pad, np.where(pad >= 129 * 129, score - 3, score), np.zeros((len(pad), 3))


def play(net, opponent, player, jobs, log, tag, parallel=96):
    """jobs: (seed, team of the candidate). player None = the candidate is `net` itself, playing its top move."""
    from junqi import SEATS, judge
    from junqi.agent import pad_legal, select_rows
    from junqi.search import information_state
    todo, live = list(jobs)[::-1], []
    table = getattr(player, "deal", None) or (lambda seed, team: deal(seed))   # a player may bring its own layouts
    while todo or live:
        while todo and len(live) < parallel:
            seed, team = todo.pop()
            live.append([seed, team, judge.game_from_layouts(table(seed, team), first=seed % SEATS, allow_pass=True, direction=1), 0, 0.0])
        ours = [g for g in live if int(g[2].turn) % 2 == g[1]]
        for pol, part in ((opponent, [g for g in live if int(g[2].turn) % 2 != g[1]]), (net if player is None else None, ours)):
            if part and pol is not None:
                b = judge.batch_from_games([g[2] for g in part])
                obs = b.observe(history_limit=pol.history_length, canonical=True)
                ids, off = b.legal_actions(canonical=True)
                o, i, f = select_rows(obs, ids, off, np.arange(len(part)))
                _, lg, _ = pol.predict(o, i, f)
                for g, a in zip(part, pad_legal(i, f)[np.arange(len(part)), np.asarray(lg).argmax(1)]):
                    g[2].step(int(a), canonical=True)
                    g[3] += 1
        if player is not None:
            ask = [lambda s=information_state(g[2], 256), k=(g[0], g[1], g[3]): player.choose(s, np.random.default_rng(k)) for g in ours]
            t, shared = time.time(), getattr(player, "shared", None)
            moves = shared.run(ask, 48) if shared else [f() for f in ask]
            for g, move in zip(ours, moves):
                g[2].step(int(move), canonical=True)
                g[3], g[4] = g[3] + 1, g[4] + (time.time() - t) / len(ours)
        for g in [g for g in live if g[2].done]:
            w = int(g[2].winner)
            log.write(json.dumps(dict(tag=tag, seed=g[0], team=g[1], score=.5 if w < 0 else float(w % 2 == g[1]), plies=g[3], player_seconds=round(g[4], 1))) + "\n")
            log.flush()
            live.remove(g)


def pairs(rows, tag, seeds):
    r = {(x["seed"], x["team"]): x["score"] for x in rows if x["tag"] == tag}
    return np.array([(r[s, 0] + r[s, 1]) / 2 for s in seeds])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("screen", "games", "selftest"))
    ap.add_argument("player", nargs="?")
    ap.add_argument("--deals", type=int)
    ap.add_argument("--user-agreed", metavar="WORDS", help="games only: what the user said when agreeing to the overnight run")
    a = ap.parse_args()
    if a.mode == "games" and not a.user_agreed:
        sys.exit("the long run occupies this PC for about 17 hours: it needs the user's agreement first (--user-agreed \"their words\")")
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # no idle sleep while running
    from junqi.agent import CheckpointPolicy
    from junqi.concurrent_search import SharedPolicy
    from safe_file import write_json
    net = lambda p: CheckpointPolicy(p, "cuda", True, temperature=0.0, precision="bf16")
    OUT.mkdir(parents=True, exist_ok=True)
    base = StandIn() if a.mode == "selftest" else net(BASE)
    if a.mode == "selftest":
        class Bare:
            shared = None

            def choose(self, s, rng):
                _, lg, _ = (self.shared or base).predict({k: v[None] for k, v in s.observation.items()}, s.model_actions, np.array([0, len(s.model_actions)]))
                return int(s.step_actions[int(np.argmax(lg[0][:len(s.model_actions)]))])
        f, merged = OUT / "selftest.jsonl", Bare()
        merged.shared = SharedPolicy(base)
        jobs = [(s, t) for s in range(130900, 130920) for t in (0, 1)]
        with open(f, "w", encoding="utf-8") as log:
            for tag, who in (("bare", None), ("one", Bare()), ("merged", merged)):
                play(base, base, who, jobs, log, tag)
        got = {}
        for x in (json.loads(x) for x in open(f, encoding="utf-8")):
            got.setdefault(x["tag"], {})[x["seed"], x["team"]] = (x["score"], x["plies"])
        assert len(got["bare"]) == len(jobs) and got["bare"] == got["one"] == got["merged"], "searching side by side changed a game"
        assert all(got["one"][s, 0][1] == got["one"][s, 1][1] and got["one"][s, 0][0] + got["one"][s, 1][0] == 1 for s, _ in jobs), got["one"]
        assert merged.shared.batches * 4 < merged.shared.rows, "the calls were not merged"
        return print(f"selftest ok: {len(jobs)} games alike three ways, score 0.5, {merged.shared.rows // merged.shared.batches} moves per network call")
    module, name = a.player.split(":")
    who, n = getattr(importlib.import_module(module), name)(), a.deals or dict(screen=150, games=450)[a.mode]
    seeds, f = list(range(SEED[a.mode], SEED[a.mode] + n)), OUT / f"{a.mode}-{module}-{name}.jsonl"
    rows = [json.loads(x) for x in open(f, encoding="utf-8")] if f.exists() else []
    matches = [("vs-base", base, who)]
    if a.mode == "games":
        for k, p in OUTSIDE.items():
            o = net(p)
            matches += [(f"base-vs-{k}", o, None), (f"vs-{k}", o, who)]
    with open(f, "a", encoding="utf-8") as log:
        for tag, opponent, player in matches:
            done = {(x["seed"], x["team"]) for x in rows if x["tag"] == tag}
            play(base, opponent, player, [(s, t) for s in seeds for t in (0, 1) if (s, t) not in done], log, tag)
    rows = [json.loads(x) for x in open(f, encoding="utf-8")]
    from generation import mean_se
    m, e = mean_se(list(pairs(rows, "vs-base", seeds)))
    out = dict(player=a.player, user_agreed=a.user_agreed, layouts="human-eval.json", pairs=n, score=round(m, 4), se=round(e, 4))
    if a.mode == "games":
        d = [pairs(rows, "vs-base", seeds) - .5] + [pairs(rows, f"vs-{k}", seeds) - pairs(rows, f"base-vs-{k}", seeds) for k in OUTSIDE]
        (g, ge), (o, oe) = mean_se(list(np.mean(d, 0))), mean_se(list(np.mean(d[1:], 0)))
        out["direct"] = {k: [round(x, 4) for x in mean_se(list(pairs(rows, f"vs-{k}", seeds)))] for k in OUTSIDE}  # plain score against them
        out.update(gain=round(g, 4), se=round(ge, 4), outside=round(o, 4), outside_se=round(oe, 4), parts={k: [round(x, 4) for x in mean_se(list(v))] for k, v in zip(["base", *OUTSIDE], d)})
    write_json(OUT / f"{a.mode}.json", out)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

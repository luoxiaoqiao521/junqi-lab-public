"""Everything that helps in one player: the network with its own chosen layouts, DeepJunqi's search with belief v4, and every certain win.
Whole games against DeepJunqi's published models, which play ordinary layouts of no library and their top move.

usage: full_player.py match gen18118|gen11916 OUT.jsonl [--model CK] [--choice CHOICE.json] [--deals 100] [--minutes 150]    resumable; two at once is fine
       full_player.py report OUT.json LOG.jsonl...       | selftest
Every deal twice with the teams swapped. The same deals are also played (seconds, no search) by djh1 with ordinary layouts = "bare", and by the
network with its chosen layouts = "layouts", so the report shows what the search adds and what everything together adds to djh1.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("JUNQI_DJ", "D:/junqi-dj")
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/p3b")]
import search_match as M  # noqa: E402
from dj_search_games import V4, DeepJunqiSearch  # noqa: E402

SEED, LAYOUTS = 192000, ROOT / "data/derived/layouts-dj/human-eval-clean.json"


def read(path):
    return np.asarray(json.load(open(path, encoding="utf-8"))["layouts"], np.uint8)


def table(seed, team, own, clean):
    """Four seats: ours from `own`, the enemies' from `clean`; the enemies' layouts depend on the seed alone."""
    r, out = np.random.default_rng([seed, 1]), np.zeros((4, 25), np.uint8)
    out[[1 - team, 3 - team]] = clean[r.choice(len(clean), 2, replace=False)]
    out[[team, team + 2]] = own[r.choice(len(own), 2, replace=False)]
    return out


class FullPlayer(DeepJunqiSearch):
    def __init__(self, net, belief, own, clean):
        super().__init__(net, belief)
        self.own, self.clean, self.sure = own, clean, 0
        from attack_player import ready
        ready()

    def deal(self, seed, team):
        return table(seed, team, self.own, self.clean)

    def choose(self, state, rng):
        from attack_player import win_chain
        sure = win_chain(state, rng)
        self.sure += bool(sure)
        return sure[0] if sure else super().choose(state, rng)


def quick(net, opponent, jobs, own, clean):
    """{(seed, team): our score} of the network without search on the same deals."""
    from loss_review import greedy_games
    out = {}
    for t in (0, 1):
        part = [s for s, x in jobs if x == t]
        won = greedy_games((net, opponent) if t == 0 else (opponent, net), np.stack([table(s, t, own, clean) for s in part]), np.array(part) % 4)[1]
        out.update({(s, t): .5 if w < 0 else float(w == t) for s, w in zip(part, won)})
    return out


def report(out, logs):
    from safe_file import write_json
    res, all_gain = {}, []
    for f in logs:
        rows = [json.loads(x) for x in open(f, encoding="utf-8")]
        got = {}
        for x in rows:
            got.setdefault(x["tag"], {})[x["seed"], x["team"]] = x["score"]
        done = sorted(s for s, t in got.get("full", {}) if t == 0 and (s, 1) in got["full"])
        if len(done) < 2:
            continue
        p = {k: np.array([(v[s, 0] + v[s, 1]) / 2 for s in done]) for k, v in got.items()}
        ms = lambda x: [round(float(x.mean()), 4), round(float(x.std(ddof=1) / len(x) ** .5), 4)]
        res[rows[0]["opponent"]] = dict(pairs=len(done), full=ms(p["full"]), layouts=ms(p["layouts"]), bare=ms(p["bare"]), gain_over_bare=ms(p["full"] - p["bare"]),
                                        search_adds=ms(p["full"] - p["layouts"]), player=rows[0]["player"])
        all_gain.append(p["full"] - p["bare"])
    n = min(map(len, all_gain))
    m = np.mean([g[:n] for g in all_gain], 0)
    res["mean_gain_over_djh1"] = [round(float(m.mean()), 4), round(float(m.std(ddof=1) / n ** .5), 4)]
    write_json(out, res)
    print(json.dumps(res, indent=1))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("match", "report", "selftest"))
    ap.add_argument("names", nargs="*")
    ap.add_argument("--model", default=M.BASE)
    ap.add_argument("--choice", default=str(ROOT / "build/layouts/choice.json"))
    ap.add_argument("--deals", type=int, default=100)
    ap.add_argument("--minutes", type=float, default=150)
    a = ap.parse_args()
    if a.mode == "selftest":
        return selftest()
    if a.mode == "report":
        return report(a.names[0], a.names[1:])
    from junqi.agent import CheckpointPolicy
    from junqi.search import BeliefSampler
    net = lambda p: CheckpointPolicy(p, "cuda", True, temperature=0.0, precision="bf16")
    t0, log, own, clean = time.time(), Path(a.names[1]), read(a.choice), read(LAYOUTS)
    ours, foe = net(a.model), net(M.OUTSIDE[a.names[0]])
    who = dict(model=a.model, choice=a.choice)
    old = [json.loads(x) for x in open(log, encoding="utf-8")] if log.exists() else []
    if old and old[0]["player"] != who:
        sys.exit(f"{log} belongs to another player: {old[0]['player']}")
    jobs = [(s, t) for s in range(SEED, SEED + a.deals) for t in (0, 1)]
    with open(log, "a", encoding="utf-8") as f:
        write = lambda tag, s, t, x, **k: f.write(json.dumps(dict(tag=tag, opponent=a.names[0], player=who, seed=s, team=t, score=x, **k)) + "\n")
        if not old:
            base = ours if a.model == M.BASE else net(M.BASE)
            for tag, (n, lay) in dict(bare=(base, clean), layouts=(ours, own)).items():
                for (s, t), x in quick(n, foe, jobs, lay, clean).items():
                    write(tag, s, t, x)
            f.flush()
        full = FullPlayer(ours, BeliefSampler.load(V4, "cuda", precision="bf16"), own, clean)
        done = {(x["seed"], x["team"]) for x in old if x["tag"] == "full"}
        todo = [j for j in jobs if j not in done]

        class Log:                                                            # search_match.play writes one line per finished game
            write = staticmethod(lambda line: write("full", *(lambda x: (x["seed"], x["team"], x["score"]))(json.loads(line)), plies=json.loads(line)["plies"]))
            flush = staticmethod(f.flush)
        for lo in range(0, len(todo), 50):
            if time.time() - t0 > 60 * a.minutes:
                break
            M.play(ours, foe, full, todo[lo:lo + 50], Log, "full")
            print(f"{lo + len(todo[lo:lo + 50])} of {len(todo)} games against {a.names[0]}, {time.time() - t0:.0f} s, certain wins played {full.sure}", flush=True)


def selftest():
    """CPU, stand-in network, rule-drawn boards: our layouts at our seats, the enemies' the same for both teams, one log line per game."""
    import io
    from junqi import judge
    from junqi.search import sample_worlds
    clean, own = read(LAYOUTS), read(ROOT / "build/layouts/choice.json")
    for t in (0, 1):
        x = table(5, t, own, clean)
        assert all((own == x[s]).all(1).any() for s in (t, t + 2)) and all((clean == x[s]).all(1).any() for s in (1 - t, 3 - t))
    assert (table(5, 0, own, clean)[[1, 3]] == table(5, 1, own, clean)[[0, 2]]).all()
    net, seen, plain = M.StandIn(), [], judge.game_from_layouts
    who, log = FullPlayer(net, sample_worlds, own, clean), io.StringIO()
    judge.game_from_layouts = lambda x, **k: (seen.append((np.array(x), k["first"])), plain(x, **k))[1]
    try:
        M.play(net, net, who, [(192990, 0), (192991, 1)], log, "full")
    finally:
        judge.game_from_layouts = plain
    dealt = {int(f): x for x, f in seen[:2]}
    assert all((dealt[s % 4] == table(s, t, own, clean)).all() for s, t in ((192990, 0), (192991, 1)))
    rows = [json.loads(x) for x in log.getvalue().splitlines()]
    assert {(x["seed"], x["team"]) for x in rows} == {(192990, 0), (192991, 1)}
    q = quick(net, net, [(192990, 0), (192990, 1)], clean, clean)
    assert set(q.values()) <= {0.0, .5, 1.0} and len(q) == 2
    print("selftest ok", rows)


if __name__ == "__main__":
    main()

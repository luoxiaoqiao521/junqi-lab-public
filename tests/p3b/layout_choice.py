"""Which layouts does our model win with? DeepJunqi trains a layout policy for its frozen move network; we dealt layouts at random.

usage: layout_choice.py explore OUT.npz --minutes M      resumable; djh1 at all seats, layouts drawn at random from the local library human-train.json
       layout_choice.py narrow EXPLORE.npz OUT.json --minutes M     the most promising layouts, each played many times by our team
       layout_choice.py test CHOICE.json OUT.json [--deals 300]     fresh deals, opponents on layouts that are in no library
       layout_choice.py grow EXPLORE.npz GAMES.npz --choice OUT.json --games N [--minutes M] [--after CHOICE.json]   better layouts than the library has; resumable
       layout_choice.py player CHOICE.json OUT.json [--deals 300]   score of the network with its own layouts per deal, opponents on ordinary layouts
       layout_choice.py selftest                         CPU, seconds
--model CHECKPOINT: whose layouts are chosen, tested or played (default djh1). --after CHOICE.json: narrow starts from these layouts and the
best predicted ones. tools/nine_hours.py uses both after each round of training.
explore  win value of a layout = sum over its 25 squares (ridge regression on kind x square, partners together, enemies subtracted): a few games per
         layout are enough because layouts share squares
narrow   the POOL layouts with the best predicted value; our two seats get two different ones, the enemies random library layouts; half of the games
         against djh1, half against gen18118 (never gen11916). Repeatedly the worse half is dropped, by games actually won
choice   the KEEP best, at most 2 per family (fewer than 6 differing squares), so that an opponent cannot simply learn one layout
grow     the best layouts so far and legal swaps of two or four of their pieces play for our team; a layout's value is what the squares predict
         (fitted on all games so far) corrected by its own games. Only games won decide who stays. Opponents: FIELD, half of the games with a
         little chance in their moves, so that a layout cannot win by fitting one opponent's habits; gen11916 is not used.
         --varied: flag, marshal, army and bombs may not sit on the same square in too many layouts (CAPS), so that an opponent who meets us
         again cannot know them
test     same deals twice: our team with chosen layouts, and with layouts from human-eval-clean.json like everybody else. Gain = difference, for
         djh1, gen18118 and gen11916. Rule, fixed before the run: mean gain at least 1.645 SE above 0 and gen11916 (never used to choose) not below 0
Both teams keep their own networks. A choice helps the player only if the match allows choosing one's layout, as real games do.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools"), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
DATA = HERE.parents[1] / "data/derived/layouts-dj"
BATCH, POOL, KEEP, FAMILY, PER_FAMILY, ELITE = 1024, 512, 48, 6, 2, 64
FIELD, WARM = ("djh1", "gen18118", "HV16"), 0.5
CAPS = {11: .6, 8: .3, 7: .3, 10: .4}   # --varied: flag, marshal, army, bomb on the same square in at most this share of the layouts


def library(name="human-train"):
    return np.asarray(json.load(open(DATA / f"{name}.json", encoding="utf-8"))["layouts"], np.uint8)


def networks(model=None):
    """ours = the network that plays our seats; the others only as opponents."""
    from junqi.agent import CheckpointPolicy
    from search_match import BASE, OUTSIDE
    paths = dict(djh1=BASE, HV16=str(HERE.parents[1] / "data/derived/hv16/dj-soup-cool.pt"), **OUTSIDE)
    nets = {k: CheckpointPolicy(p, "cuda", True, temperature=0.0, precision="bf16") for k, p in paths.items()}
    return dict(nets, ours=CheckpointPolicy(model, "cuda", True, temperature=0.0, precision="bf16") if model else nets["djh1"])


def squares(layouts):
    """[n, 25] kinds -> [n, 300] one-hot kind x square."""
    return np.eye(12, dtype=np.float32)[np.asarray(layouts, int)].reshape(len(layouts), 300)


def fit(lib, seats, won, ridge=30.0):
    """seats [n, 4] library indices, won [n] team or -1 -> value of every library layout (win-rate units, mean 0)."""
    X = squares(lib)
    D = X[seats[:, 0]] + X[seats[:, 2]] - X[seats[:, 1]] - X[seats[:, 3]]
    y = np.where(won < 0, 0.0, np.where(won == 0, 0.5, -0.5))
    w = np.linalg.solve(D.T @ D + ridge * np.eye(D.shape[1]), D.T @ y)
    v = X @ w
    return v - v.mean()


def explore(a):
    from loss_review import greedy_games
    lib, net, t0 = library(), networks()["djh1"], time.time()
    old = np.load(a.out) if Path(a.out).exists() else None   # continue: earlier games are kept
    S, W = ([], []) if old is None else ([old["seats"]], [old["won"]])
    while time.time() - t0 < 60 * a.minutes:
        r = np.random.default_rng([a.seed, sum(map(len, S))])   # never the same draws twice after a restart
        s = r.integers(len(lib), size=(BATCH, 4))
        _, w = greedy_games((net, net), lib[s], np.arange(BATCH) % 4)
        S.append(s), W.append(w)
        np.savez(a.out, seats=np.concatenate(S), won=np.concatenate(W))
        print(sum(map(len, S)), "games", round(time.time() - t0), "s", flush=True)
    S, W = np.concatenate(S), np.concatenate(W)
    h = len(S) // 2  # does the value learned on one half predict the games of the other half?
    v = fit(lib, S[:h], W[:h])
    d = v[S[h:, 0]] + v[S[h:, 2]] - v[S[h:, 1]] - v[S[h:, 3]]
    top = np.argsort(-np.abs(d))[: len(d) // 4]
    ok = W[h:][top]
    print("held-out check: in the quarter with the largest predicted difference the predicted team scores",
          round(float(np.mean(np.where(ok < 0, .5, ok == (d[top] < 0)))), 3), "| spread of layout values", round(float(v.std()), 4))


def team_games(nets, opponents, ours, theirs, r):
    """Our team (random side) with layouts ours [n, 2, 25] against theirs [n, 2, 25]; opponents: name per game. Returns our score per game."""
    from loss_review import greedy_games
    n, score = len(ours), np.zeros(len(ours))
    side, first = r.integers(2, size=n), r.integers(4, size=n)
    names = np.array(opponents)
    for k in sorted(set(opponents)):
        for t in (0, 1):
            q = np.flatnonzero((names == k) & (side == t))
            for i in range(0, len(q), BATCH):
                p = q[i:i + BATCH]
                L = np.zeros((len(p), 4, 25), np.uint8)
                L[:, [t, t + 2]], L[:, [1 - t, 3 - t]] = ours[p], theirs[p]
                _, w = greedy_games((nets["ours"], nets[k]) if t == 0 else (nets[k], nets["ours"]), L, first[p])
                score[p] = np.where(w < 0, .5, w == t)
    return score


def mixed_games(nets, names, side, warm, layouts, first, r):
    """Winner teams of games in one batch, each with its own opponent on its own side. warm: temperature of the opponent's moves, 0 = top move."""
    from junqi import NO_ACTION, SEATS, judge
    from junqi.agent import pad_legal, select_rows
    from loss_review import team_that_won
    names, first = np.asarray(names), np.asarray(first)
    b = judge.batch_from_games([judge.game_from_layouts(x, first=int(f), allow_pass=True, direction=1) for x, f in zip(layouts, first)])
    while True:
        obs = b.observe(history_limit=256, canonical=True)
        act = np.flatnonzero(obs["global"][:, 4] == 0)
        if not act.size:
            return team_that_won(obs["global"][:, 5], first)
        ids, off = b.legal_actions(canonical=True)
        actor = (first[act] - obs["global"][act, 11]) % SEATS
        who = np.where(actor % 2 == side[act], "ours", names[act])
        x = np.full(len(first), NO_ACTION, np.int32)
        for k in np.unique(who):
            q = act[who == k]
            rows, rid, roff = select_rows(obs, ids, off, q)
            lg = np.asarray(nets[k].predict(rows, rid, roff)[1], np.float64)
            if k != "ours":
                lg = lg + warm[q, None] * r.gumbel(size=lg.shape)
            x[q] = pad_legal(rid, roff)[np.arange(len(q)), lg.argmax(1)]
        b.step(x, canonical=True)


def distinct(order, lib, keep, varied=False):
    """Best first, at most PER_FAMILY layouts that differ from each other in fewer than FAMILY squares; varied: and within CAPS."""
    out, used = [], np.zeros((12, 25), int)
    most = np.array([CAPS.get(k, 1) for k in range(12)]) * keep if varied else np.full(12, keep)
    for i in order:
        if (used[lib[i], np.arange(25)] + 1 <= most[lib[i]]).all() and sum((lib[i] != lib[j]).sum() < FAMILY for j in out) < PER_FAMILY:
            out.append(int(i))
            used[lib[i], np.arange(25)] += 1
        if len(out) == keep:
            break
    return out


def narrow(a):
    lib, nets, r, z, t0 = library(), networks(a.model), np.random.default_rng(a.seed + 1), np.load(a.file), time.time()
    v = fit(lib, z["seats"], z["won"])
    before = json.load(open(a.after, encoding="utf-8"))["library_index"] if a.after else []
    pool = distinct([*before, *(i for i in np.argsort(-v) if i not in set(before))], lib, POOL)
    n, s, rounds = np.zeros(len(lib)), np.zeros(len(lib)), 0
    while True:
        spent = time.time() - t0
        reps = 6
        c = np.concatenate([r.permutation(pool) for _ in range(2 * reps)])
        c = c[: len(c) // 2 * 2].reshape(-1, 2)
        c = c[c[:, 0] != c[:, 1]]
        x = team_games(nets, [("djh1", "gen18118")[i % 2] for i in range(len(c))], lib[c], lib[r.integers(len(lib), size=c.shape)], r)
        for k in (0, 1):
            np.add.at(n, c[:, k], 1), np.add.at(s, c[:, k], x)
        rounds += 1
        mean = (s[pool] + 10 * x.mean()) / (n[pool] + 10)
        print("round", rounds, len(pool), "layouts", len(c), "games, our score", round(float(x.mean()), 4), "best", round(float(mean.max()), 3), round(time.time() - t0), "s", flush=True)
        pool = [pool[i] for i in np.argsort(-mean)]
        if len(pool) > KEEP:
            pool = pool[: max(KEEP, len(pool) // 2)]
        elif spent > 60 * a.minutes or rounds >= 8:
            break
    json.dump(dict(format="junqi-human-layouts-v2", ruleset="four-dark-v1", layouts=lib[pool].tolist(), library_index=pool, model=a.model or "djh1",
                   score=[round(float(s[i] / n[i]), 3) for i in pool], games=[int(n[i]) for i in pool]), open(a.out, "w"))


def spread(x):
    """[n, 2, 25] layouts of a team -> [n, 300]: both partners' pieces on their squares."""
    return squares(x[:, 0]) + squares(x[:, 1])


class Games:
    """All games of the search so far: a value for any layout, in win-rate units around our mean score."""
    OWN = 100.0   # games after which a layout's own results weigh as much as the prediction from its squares

    def __init__(self, lib, z, path):
        self.path, self.lib = path, lib
        e = np.where(z["won"] < 0, 0.0, np.where(z["won"] == 0, .5, -.5))   # exploring games: teams 0 and 1 both djh1
        self.base = lib[z["seats"][:, [0, 2]]], lib[z["seats"][:, [1, 3]]], e
        self.g = {k: v for k, v in np.load(path).items()} if Path(path).exists() else dict(
            ours=np.zeros((0, 2, 25), np.uint8), theirs=np.zeros((0, 2, 25), np.uint8), foe=np.zeros(0, int), score=np.zeros(0))

    def add(self, **new):
        self.g = {k: np.concatenate([v, new[k]]) for k, v in self.g.items()}
        np.savez(str(self.path) + ".part.npz", **self.g)
        Path(str(self.path) + ".part.npz").replace(self.path)

    def refit(self, ridge=30.0):
        g = self.g
        D = np.concatenate([spread(self.base[0]) - spread(self.base[1]), spread(g["ours"]) - spread(g["theirs"])])
        side = np.zeros((len(D), 2 * len(FIELD)))                             # our mean score against each opponent, cold and warm
        side[np.arange(len(self.base[2]), len(D)), g["foe"]] = 1
        y = np.concatenate([self.base[2], g["score"] - .5])
        A = np.concatenate([D, side], 1)
        w = np.linalg.solve(A.T @ A + np.diag([ridge] * D.shape[1] + [1e-3] * side.shape[1]), A.T @ y)
        self.w = w[:300]
        self.zero = float((squares(self.lib) @ self.w).mean())
        rest = g["score"] - .5 - side[len(self.base[2]):] @ w[300:] + spread(g["theirs"]) @ self.w - 2 * self.zero
        n, s = {}, {}
        part = [squares(g["ours"][:, i]) @ self.w - self.zero for i in (0, 1)]
        for i in (0, 1):                                                      # what is left of the result for this partner alone
            for k, own in zip(map(bytes, g["ours"][:, i]), rest - part[1 - i]):
                n[k], s[k] = n.get(k, 0) + 1, s.get(k, 0.0) + float(own)
        self.n, self.s = n, s

    def value(self, layouts):
        p = squares(layouts) @ self.w - self.zero
        n = np.array([self.n.get(x.tobytes(), 0) for x in layouts])
        s = np.array([self.s.get(x.tobytes(), 0.0) for x in layouts])
        return (s + self.OWN * p) / (n + self.OWN)


def swaps(layouts, legal, r):
    """One or two legal exchanges of different pieces in each layout."""
    out = np.array(layouts)
    for x in out:
        todo = 1 + int(r.integers(2))
        while todo:
            i, j = r.integers(25, size=2)
            if x[i] != x[j] and legal[x[i], j] and legal[x[j], i]:
                x[i], x[j] = x[j], x[i]
                todo -= 1
    return out


def grow(a):
    lib, nets, t0 = library(), networks(a.model), time.time()
    games, legal = Games(lib, np.load(a.file), a.out), squares(lib).reshape(-1, 25, 12).any(0).T
    r = np.random.default_rng([a.seed, len(games.g["score"])])
    games.refit()
    extra = np.asarray(json.load(open(a.after, encoding="utf-8"))["layouts"], np.uint8) if a.after else lib[:0]
    known = np.concatenate([extra, lib])
    seen = lambda least: np.array([np.frombuffer(k, np.uint8) for k, n in games.n.items() if n >= least], np.uint8).reshape(-1, 25)
    while len(games.g["score"]) < a.games and time.time() - t0 < 60 * a.minutes:
        if (Path(a.out).parent / "stop").exists():
            sys.exit("stopped by request; the same command continues")
        have = np.unique(np.concatenate([known, seen(1)]), axis=0)
        best = have[distinct(np.argsort(-games.value(have)), have, ELITE, a.varied)]
        child = np.unique(swaps(best[r.integers(ELITE, size=40 * ELITE)], legal, r), axis=0)
        child = child[np.argsort(-games.value(child))[:3 * ELITE]]           # the most promising swaps get games, the rest none
        team = np.concatenate([best, child])
        pairs = np.concatenate([r.permutation(len(team)) for _ in range(2 * BATCH // len(team))]).reshape(-1, 2)
        n = len(pairs)
        ours, theirs, foe, side = team[pairs], lib[r.integers(len(lib), size=(n, 2))], r.permutation(n) % (2 * len(FIELD)), r.integers(2, size=n)
        deal = np.zeros((n, 4, 25), np.uint8)
        for i in (0, 1):
            deal[np.arange(n), side + 2 * i], deal[np.arange(n), 1 - side + 2 * i] = ours[:, i], theirs[:, i]
        won = mixed_games(nets, np.array(FIELD)[foe // 2], side, WARM * (foe % 2), deal, r.integers(4, size=n), r)
        score = np.where(won < 0, .5, won == side)
        games.add(ours=ours, theirs=theirs, foe=foe, score=score)
        games.refit()
        print(len(games.g["score"]), "games", round(time.time() - t0), "s, our score", round(float(score.mean()), 4), "| best", ELITE, "value",
              round(float(games.value(best).mean()), 4), "after", int(np.median([games.n[x.tobytes()] for x in best])), "games each", flush=True)
    played = seen(24 if a.varied else min(60, sorted(games.n.values())[-min(len(games.n), 4 * KEEP)]))   # enough games of their own
    pick = distinct(np.argsort(-games.value(played)), played, KEEP, a.varied)
    from safe_file import write_json
    write_json(a.choice, dict(format="junqi-human-layouts-v2", ruleset="four-dark-v1", layouts=played[pick].tolist(), model=a.model or "djh1", total_games=len(games.g["score"]),
                              value=[round(float(x), 4) for x in games.value(played[pick])], games=[int(games.n[played[i].tobytes()]) for i in pick]))


def player(a):
    pick, clean, nets = np.asarray(json.load(open(a.file, encoding="utf-8"))["layouts"], np.uint8), library("human-eval-clean"), networks(a.model)
    r = [np.random.default_rng([s, 1]) for s in range(a.seed, a.seed + a.deals)]
    theirs = np.stack([clean[q.choice(len(clean), 2, replace=False)] for q in r])
    ours = np.stack([pick[q.choice(len(pick), 2, replace=False)] for q in r])
    rows = {k: np.mean([team_games(nets, [k] * a.deals, ours, theirs, np.random.default_rng([a.seed, i])) for i in range(2)], 0).tolist()
            for k in ("djh1", "gen18118", "gen11916")}
    from safe_file import write_json
    write_json(a.out, dict(model=a.model or "djh1", choice=a.file, seed=a.seed, scores=rows))
    print({k: round(float(np.mean(v)), 4) for k, v in rows.items()})


def test(a):
    pick = np.asarray(json.load(open(a.file, encoding="utf-8"))["layouts"], np.uint8)
    clean, nets, out, D = library("human-eval-clean"), networks(a.model), {}, []
    for k in a.against:
        seeds = range(a.seed + 10000, a.seed + 10000 + a.deals)
        rows = {}
        for arm in ("chosen", "ordinary"):
            r = [np.random.default_rng([s, 1]) for s in seeds]
            theirs = np.stack([clean[q.choice(len(clean), 2, replace=False)] for q in r])
            ours = np.stack([(pick if arm == "chosen" else clean)[q.choice(len(pick if arm == "chosen" else clean), 2, replace=False)] for q in r])
            rows[arm] = np.mean([team_games(nets, [k] * a.deals, ours, theirs, np.random.default_rng([a.seed, i])) for i in range(2)], 0)  # two sides / first seats
        d = rows["chosen"] - rows["ordinary"]
        D.append(d)
        out[k] = dict(chosen=round(float(rows["chosen"].mean()), 4), ordinary=round(float(rows["ordinary"].mean()), 4),
                      gain=round(float(d.mean()), 4), se=round(float(d.std(ddof=1) / len(d) ** .5), 4))
        print(k, out[k], flush=True)
    m = np.mean(D, 0)
    out["mean"] = dict(gain=round(float(m.mean()), 4), se=round(float(m.std(ddof=1) / len(m) ** .5), 4), deals=a.deals)
    if len(a.against) == 3:
        out["passes"] = bool(m.mean() - 1.645 * m.std(ddof=1) / len(m) ** .5 > 0 and out["gen11916"]["gain"] >= 0)
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out))


def selftest():
    import loss_review as R
    R.judge_check()  # movers and winners of greedy_games against the judge, all first seats
    r, lib = np.random.default_rng(0), library()[:600]
    true = squares(lib) @ r.normal(0, .02, 300)   # invented values: the regression must find them again from game results
    s = r.integers(len(lib), size=(12000, 4))
    p = .5 + (true[s[:, 0]] + true[s[:, 2]] - true[s[:, 1]] - true[s[:, 3]])
    v = fit(lib, s, np.where(r.random(len(s)) < p, 0, 1))
    assert np.corrcoef(v, true)[0, 1] > .8, np.corrcoef(v, true)
    k = distinct(np.argsort(-v), lib, 40)
    assert all(sum((lib[i] != lib[j]).sum() < FAMILY for j in k[:q]) < PER_FAMILY for q, i in enumerate(k))
    k = distinct(np.argsort(-v), lib, 40, True)
    assert len(k) == 40 and all((lib[k] == kind).mean(0).max() <= c for kind, c in CAPS.items())
    nets = dict(ours=R.Fast(7919), other=R.Fast(6007))   # equal treatment: our own seats must get our layouts and our network
    ours, theirs = lib[r.integers(600, size=(16, 2))], lib[r.integers(600, size=(16, 2))]
    seen, plain = [], R.greedy_games
    R.greedy_games = lambda n, L, f: (seen.append((n, L)), plain(n, L, f))[1]
    team_games(nets, ["other"] * 16, ours, theirs, r)
    R.greedy_games = plain
    for n, L in seen:
        t = 0 if n[0] is nets["ours"] else 1
        assert n[t] is nets["ours"] and all(any((x[[t, t + 2]] == o).all() for o in ours) and any((x[[1 - t, 3 - t]] == o).all() for o in theirs) for x in L)
    mixed_check(r, lib)
    grow_check(lib, .3 * true, r)                                           # about as strong as measured for djh1
    print("selftest ok")


def mixed_check(r, lib):
    """One mixed batch must give the games of greedy_games, for every opponent and side; and a warm opponent must play differently."""
    import loss_review as R
    nets = dict(ours=R.Fast(7919), a=R.Fast(6007), b=R.Fast(5003))
    n = 24
    L, names, side, first = lib[r.integers(600, size=(n, 4))], np.array(["a", "b"])[np.arange(n) % 2], np.arange(n) // 2 % 2, np.arange(n) % 4
    got, want = mixed_games(nets, names, side, np.zeros(n), L, first, r), np.zeros(n, int)
    for k in "ab":
        for t in (0, 1):
            q = np.flatnonzero((names == k) & (side == t))
            want[q] = R.greedy_games((nets["ours"], nets[k]) if t == 0 else (nets[k], nets["ours"]), L[q], first[q])[1]
    assert (got == want).all() and len(set(want.tolist())) > 1, (got, want)
    assert (mixed_games(nets, names, side, np.full(n, 50.0), L, first, r) != want).any()


def grow_check(lib, true, r):
    """Invented game results, the real search: the chosen layouts must be truly better than the best of the library."""
    import tempfile
    d, real = Path(tempfile.mkdtemp()), {k: globals()[k] for k in ("mixed_games", "networks", "library")}
    w = np.linalg.lstsq(squares(lib), true, rcond=None)[0]
    v = lambda x: squares(x) @ w
    s = r.integers(len(lib), size=(6000, 4))
    p = .5 + true[s[:, 0]] + true[s[:, 2]] - true[s[:, 1]] - true[s[:, 3]]
    np.savez(d / "e.npz", seats=s, won=np.where(r.random(len(s)) < p, 0, 1))
    calls = []

    def played(nets, names, side, warm, layouts, first, q):
        calls.append(len(first))
        team = v(layouts[:, 0]) + v(layouts[:, 2]) - v(layouts[:, 1]) - v(layouts[:, 3])      # team 0 minus team 1
        ours = .5 + np.where(side == 0, team, -team) + np.where(np.asarray(names) == "djh1", 0, .02) + .1 * warm
        return np.where(q.random(len(ours)) < ours, side, 1 - side)
    globals().update(mixed_games=played, networks=lambda model: {}, library=lambda name="human-train": lib)
    try:
        for total in (6 * BATCH, 18 * BATCH):                                 # the second call continues the first
            grow(argparse.Namespace(file=d / "e.npz", out=d / "g.npz", choice=d / "c.json", after=None, model=None, seed=1, minutes=5, games=total, varied=False))
    finally:
        globals().update(real)
    pick = np.asarray(json.load(open(d / "c.json", encoding="utf-8"))["layouts"], np.uint8)
    legal, top = squares(lib).reshape(-1, 25, 12).any(0).T, lib[distinct(np.argsort(-true), lib, KEEP)]
    assert len(np.load(d / "g.npz")["score"]) == sum(calls) == 18 * BATCH and len(np.unique(pick, axis=0)) == KEEP
    assert all(legal[x, np.arange(25)].all() and (np.sort(x) == np.sort(lib[0])).all() for x in pick)
    gain, best = float((v(pick) - true.mean()).mean()), float((v(top) - true.mean()).mean())
    assert gain > best, (gain, best)
    print("grow: true value of the chosen layouts", round(gain, 3), "| the best of the library, if one knew them,", round(best, 3), "|", sum(calls), "games")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("explore", "narrow", "grow", "test", "player", "selftest"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--minutes", type=float, default=8)
    ap.add_argument("--deals", type=int, default=300)
    ap.add_argument("--games", type=int, default=10 ** 9, help="grow: total number of games in the file")
    ap.add_argument("--seed", type=int, default=170000)
    ap.add_argument("--model")
    ap.add_argument("--after")
    ap.add_argument("--varied", action="store_true")
    ap.add_argument("--choice")
    ap.add_argument("--against", nargs="+", default=["djh1", "gen18118", "gen11916"], help="test only")
    a = ap.parse_args()
    if a.mode == "explore":
        a.out = a.file
    dict(explore=explore, narrow=narrow, grow=grow, test=test, player=player, selftest=lambda _: selftest())[a.mode](a)

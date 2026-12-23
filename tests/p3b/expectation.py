"""Would a person who holds this layout have moved like that? Weights for every layout an opponent could have (LAYOUT-library-matching, plan expectation-check).

usage: expectation.py collect OUT.npz [--split eval|train|net] [--model human.pt] [--items 320] [--fit 256] [--free 64] [--device cuda]
       expectation.py judge EVAL.npz [--tune TRAIN.npz]        CPU
       expectation.py selftest                                 CPU, about a minute
One item = one real game, one viewer, one enemy seat, one moment (moves 60-89, 90-129 or 130-199, the viewer to move). Only what the viewer saw is used:
  1 layouts of the library that contradict nothing (hard facts), at most --fit of them, drawn by how often the training games used them
    and --free layouts outside the library, drawn from setup habits under the same hard facts: the opponent may be a stranger
  2 for each a complete board that fits the record is drawn, the game is replayed on it, and at every past move of that enemy the move model says how
    likely a person holding this layout would have made the move he really made. The sum of the logs is his "story" with this layout
judge    weight = use count x exp(beta x story). beta 0 = plain elimination. Log-loss in bits per hidden living piece, by stage; beta is chosen on --tune.
The library holds only layouts of OTHER games: the training games, without the game looked at. The truth is used for scoring only.
"""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/p3b"), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
import human_moves as HM  # noqa: E402

STAGES, LIMIT = ((60, 90), (90, 130), (130, 200)), 129 * 129 + 1   # above LIMIT: giving up, not a move
HUMAN = ROOT / "data/derived/human-move/human.pt"


def library(H):
    n = Counter(bytes(x) for h in H for x in np.asarray(h["layouts"], np.uint8))
    return np.array([np.frombuffer(k, np.uint8) for k in n], np.int64), np.array(list(n.values()), float)


def stories(net, worlds, h, seat, upto):
    """[worlds] sum over the seat's moves before ply `upto` of log P(his real move | what he saw with this layout)."""
    from junqi import judge
    from junqi.agent import select_rows
    b = judge.batch_from_games([judge.game_from_layouts(w, first=h["first"], allow_pass=True, direction=1) for w in worlds])
    n, total, moves = len(worlds), np.zeros(len(worlds)), 0
    g = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=1)   # whose turn it is
    for a in h["actions"][:upto]:
        a = int(a)
        if int(g.turn) == seat and a < LIMIT:
            obs = b.observe(history_limit=256, canonical=True)
            ids, off = b.legal_actions(canonical=True)
            o, i, f = select_rows(obs, ids, off, np.arange(n))
            pad, lg, _ = net.predict(o, i, f)
            lg = np.asarray(lg, float)
            lg = lg - lg.max(1, keepdims=True)
            hit = pad == a
            assert hit.any(1).all(), "the move he made is not possible with a layout that should fit"
            total += (lg * hit).sum(1, where=hit) - np.log(np.exp(lg).sum(1))
            moves += 1
        g.step(a, canonical=True)
        b.step(np.full(n, a, np.int32), canonical=True)
    return total, moves


def item(h, viewer, seat, ply, L, use, net, a, r, belief=None):
    """None if the moment does not exist or nothing is hidden; else the arrays of one item."""
    from guess_sampler import habits
    from junqi import judge
    from junqi.search import INVENTORY, _initial_assignment, _sample_layout, build_constraints, information_state, replay_world
    g = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=1)
    for t, x in enumerate(h["actions"]):
        if g.done or (t >= ply and int(g.turn) == viewer):
            break
        g.step(int(x), canonical=True)
    if g.done or int(g.turn) != viewer or t >= len(h["actions"]):
        return None
    s = information_state(g, 256)
    c = build_constraints(s)
    dom, alive = [int(d) for d in c.domains], {int(x) for x in np.asarray(c.piece_at) if x >= 0}
    own = np.arange(25 * seat, 25 * seat + 25)
    open_ = [j for j in own if j in alive and dom[j] & (dom[j] - 1)]
    if not open_:
        return None
    m = np.array([dom[j] for j in own])
    use = use.copy()
    for x in h["layouts"] if a.split == "train" else ():                     # leave this game out of the library
        use[(L == np.asarray(x)).all(1)] -= 1
    fit = np.flatnonzero(((((1 << L) & m) != 0).all(1)) & (use > 0))
    n_fit, mass = len(fit), float(use[fit].sum() / use.sum())
    if len(fit) > a.fit:
        fit = r.choice(fit, a.fit, replace=False, p=use[fit] / use[fit].sum())
        w = np.ones(len(fit))
    else:
        w = use[fit]
    prior = np.tile(habits(L), (4, 1)) / np.maximum(np.asarray(INVENTORY, float), 1) + 1e-9
    base, worlds, kinds, weight, known = _initial_assignment(c), [], [], [], []
    for x, u in zip(L[fit], w):
        c.domains = [1 << int(x[j - own[0]]) if own[0] <= j <= own[-1] else d for j, d in enumerate(dom)]
        for _ in range(3):
            y = _sample_layout(_initial_assignment(c), r, prior)
            if y is not None and replay_world(s, y) is not None:
                worlds.append(np.asarray(y).reshape(4, 25)), kinds.append(x), weight.append(u), known.append(True)
                break
    for _ in range(a.free):
        y = _sample_layout(base, r, prior)
        if y is not None and replay_world(s, y) is not None:
            y = np.asarray(y).reshape(4, 25)
            worlds.append(y), kinds.append(y[seat].astype(np.int64)), weight.append(1.0), known.append(False)
    if not worlds:
        return None
    story, moves = stories(net, worlds, h, seat, t)
    j = np.array(open_) - own[0]
    v4 = np.zeros((0, len(j)), np.int8)
    if belief is not None:                                                   # today's guesser at the same moment, 32 boards
        v4 = np.array([np.asarray(judge.record(x)["layouts"])[seat][j] for x in belief(s, 32, r).games], np.int8).reshape(-1, len(j))
    truth = np.asarray(h["layouts"][seat], np.int64)
    return dict(ply=t, moves=moves, n_fit=n_fit, mass=mass, inlib=bool(((L == truth).all(1) & (use > 0)).any()), story=story, weight=np.array(weight), known=np.array(known),
                kinds=np.array(kinds)[:, j].astype(np.int8), truth=truth[j].astype(np.int8), mask=m[j], v4=v4)


def games_of(split):
    if split != "net":
        return HM.games(split)
    import pickle
    from junqi import SEATS, transform_action
    out = []
    for h in pickle.load(open(ROOT / "build/review-1223/net-games.pkl", "rb")):    # network games on library layouts: positive control
        from junqi import judge
        g, can = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=1), []
        for x in h["actions"][:220]:
            can.append(int(transform_action(int(x), -int(g.turn) % SEATS)))
            g.step(int(x))
        out.append(dict(layouts=h["layouts"], first=h["first"], actions=np.array(can)))
        if len(out) >= 200:
            break
    return out


def collect(a, H=None):
    from junqi.concurrent_search import SharedPolicy
    net, r, t0 = SharedPolicy(HM.load(a.model, a.device)), np.random.default_rng(a.seed), time.time()   # many items at once, their questions to the networks merged
    H = H or games_of(a.split)
    if a.split == "net":
        L = np.unique(np.asarray(json.load(open(ROOT / "data/derived/layouts-dj/human-train.json", encoding="utf-8"))["layouts"], np.int64), axis=0)
        use = np.ones(len(L))
    else:
        L, use = library(HM.games("train"))
    known = {bytes(x.astype(np.uint8)): u for x, u in zip(L, use)}
    need, jobs = (2 if a.split == "train" else 1), {True: [], False: []}
    for gi in r.permutation(len(H)):                                        # half of the items: enemies whose layout is in the library
        v = int(r.integers(4))
        for q in ((v + 1) % 4, (v + 3) % 4):
            jobs[known.get(bytes(np.asarray(H[gi]["layouts"][q], np.uint8)), 0) >= need].append((int(gi), v, q))
    todo = [x for p in zip(*(jobs[k][: a.items] for k in (True, False))) for x in p] if a.split != "net" else jobs[True]
    out, belief = [], None
    if a.belief:
        from dj_search_games import V4
        from junqi.search import BeliefSampler
        belief = net.merge_belief(BeliefSampler.load(V4, a.device, precision="bf16"))
    share = len(jobs[True]) / (len(jobs[True]) + len(jobs[False]))

    def one(gi, v, q, k):
        own = np.random.default_rng([a.seed, gi, q, k])
        x = item(H[gi], v, q, int(own.integers(STAGES[k][0], STAGES[k][1] - 3)), L, use, net, a, own, belief)
        return x and dict(x, game=gi, share=share)
    work = [(*z, k) for z in todo[: a.items] for k in range(len(STAGES))]
    for lo in range(0, len(work), 96):
        out += [x for x in net.run([lambda w=w: one(*w) for w in work[lo:lo + 96]], a.threads) if x]
        print(len(out), "items", round(time.time() - t0), "s,", net.rows // max(net.batches, 1), "questions per network call", flush=True)
    np.savez(a.file, items=np.array(out, dtype=object))
    print(len(out), "items written,", round(time.time() - t0), "s")
    return out


def loss(x, beta, floor=0.03, gate=None, careful=None):
    """(bits per piece, right kind) of one item. gate: chance that he is in the library; None = known to be.
    careful: beta for the layouts outside the library (drawn from habits, the true one is hardly ever among them)."""
    def spread(q, beta=beta):
        w = np.log(np.maximum(x["weight"][q], 1e-12)) + beta * x["story"][q]
        w = np.exp(w - w.max())
        w /= w.sum()
        return np.stack([(w[:, None] * (x["kinds"][q] == k)).sum(0) for k in range(12)], 1)
    fits = ((x["mask"][:, None] >> np.arange(12)) & 1).astype(float)
    flat = fits / fits.sum(1, keepdims=True)
    k, f = x["known"], ~x["known"]
    free = spread(f, beta if careful is None else careful) if f.any() else flat
    g = (1.0 if gate is None else gate) if k.any() else 0.0
    p = (1 - floor) * (g * (spread(k) if k.any() else 0) + (1 - g) * free) + floor * (0.5 * flat + 0.5 * free)
    t = p[np.arange(len(p)), x["truth"]]
    return -np.log2(np.maximum(t, 1e-9)).mean(), t.mean()


def signs(x, beta):
    """Public facts that tell whether his layout is in the library: how many fit, how much use they stand for, and whether his moves suit them better than strangers' layouts."""
    k, f, lme = x["known"], ~x["known"], lambda v: float(np.log(np.mean(np.exp(v - v.max()))) + v.max())
    better = beta * (lme(x["story"][k]) - lme(x["story"][f])) if k.any() and f.any() and beta else 0.0
    return np.array([1.0, np.log1p(x["n_fit"]), np.log(x["mass"] + 1e-6), float(x["n_fit"] == 0), x["ply"] / 100, np.clip(better, -20, 20)])


def fit_gate(T, beta):
    """Logistic model on training games; items are reweighted to the real share of opponents in the library."""
    F, y = np.array([signs(x, beta) for x in T]), np.array([x["inlib"] for x in T], float)
    share = np.mean([x["share"] for x in T])
    w = np.where(y > 0, share / y.mean(), (1 - share) / (1 - y.mean()))
    mu, sd = F.mean(0), F.std(0) + 1e-9
    mu[0], sd[0] = 0, 1
    Z, b = (F - mu) / sd, np.zeros(F.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-Z @ b))
        b += np.linalg.solve((Z * (w * p * (1 - p))[:, None]).T @ Z + np.eye(len(b)) * .1, Z.T @ (w * (y - p)) - .1 * b)
    return lambda x: float(1 / (1 + np.exp(-((signs(x, beta) - mu) / sd) @ b)))


def v4_loss(x, floor=0.03):
    fits = ((x["mask"][:, None] >> np.arange(12)) & 1).astype(float)
    flat = fits / fits.sum(1, keepdims=True)
    p = (1 - floor) * np.stack([(x["v4"] == k).mean(0) for k in range(12)], 1) + floor * flat if len(x["v4"]) else flat
    t = p[np.arange(len(p)), x["truth"]]
    return -np.log2(np.maximum(t, 1e-9)).mean(), t.mean()


def overall(X, T, beta, careful):
    """All opponents, in the real mixture of known and unknown layouts, nobody told who is who."""
    share = np.mean([x["share"] for x in X])
    y = np.array([x["inlib"] for x in X])
    w, g = np.where(y, share / y.mean(), (1 - share) / (1 - y.mean())), np.array([x["game"] for x in X])
    arms = {}
    for name, b, c in (("elimination", 0, 0), ("expectation check", beta, careful)):
        gate = fit_gate(T, b)
        arms[name] = np.array([loss(x, b, gate=gate(x), careful=c) for x in X])
        q = np.array([gate(x) for x in X])
        print(f"{name}: believes 'in the library' {q[y].mean():.0%} when true, {q[~y].mean():.0%} when not")
    if len(X[0]["v4"]):
        arms["belief v4"] = np.array([v4_loss(x) for x in X])
    out = {}
    for lo, hi in ((60, 130), (130, 200)):
        q = np.array([lo <= x["ply"] < hi + 3 for x in X])
        line = []
        for name, t in arms.items():
            d = (t[:, 0] - arms["expectation check"][:, 0])[q] * w[q] / w[q].mean()
            se = float(np.std([(d[g[q] == u] - d.mean()).sum() for u in np.unique(g[q])]) * len(np.unique(g[q])) ** .5 / len(d))
            line.append(f"{name} {np.average(t[q, 0], weights=w[q]):.3f} bits, right {np.average(t[q, 1], weights=w[q]):.0%}" + ("" if name == "expectation check" else f" (check better by {d.mean():+.3f} +- {se:.3f})"))
            out[f"{name} {lo}-{hi}"] = dict(bits=round(float(np.average(t[q, 0], weights=w[q])), 4), check_better_by=round(float(d.mean()), 4), se=round(se, 4))
        print(f"ALL opponents ({share:.0%} in the library), moves {lo}-{hi}: " + " | ".join(line))
    return out


def table(X, betas, **k):
    return np.array([[loss(x, b, **k) for b in betas] for x in X])          # [items, betas, 2]


def judge_(a):
    X = list(np.load(a.file, allow_pickle=True)["items"])
    B = (0, .1, .2, .3, .5, .7, 1.0)
    pick = None
    if a.tune:
        T = [x for x in np.load(a.tune, allow_pickle=True)["items"] if x["inlib"]]
        everybody = list(np.load(a.tune, allow_pickle=True)["items"])
        t = table(T, B)[:, :, 0].mean(0)
        pick = int(t.argmin())
        u = table([x for x in everybody if not x["inlib"]], B, gate=0.0)[:, :, 0].mean(0)
        careful = B[int(u.argmin())]
        print("beta chosen on training games:", B[pick], "| bits by beta", np.round(t, 3), "| for strangers", careful, np.round(u, 3))
    out = {}
    for name, use in (("in the library", lambda x: x["inlib"]), ("strangers", lambda x: not x["inlib"])):
        for lo, hi in ((60, 130), *STAGES):
            S = [x for x in X if use(x) and lo <= x["ply"] < hi + 3]
            if len(S) < 5:
                continue
            t, g = table(S, B, **({} if use is not None and name == "in the library" else dict(gate=0.0))), np.array([x["game"] for x in S])
            i = pick if pick is not None else int(t[:, :, 0].mean(0).argmin())
            if a.tune and name == "strangers":
                i = B.index(careful)
            d = t[:, 0, 0] - t[:, i, 0]
            se = float(np.std([(d[g == u] - d.mean()).sum() for u in np.unique(g)]) * len(np.unique(g)) ** .5 / len(d))
            print(f"{name}, moves {lo}-{hi}: {len(S)} items, layouts that fit {np.median([x['n_fit'] for x in S]):.0f} | bits by beta {np.round(t[:, :, 0].mean(0), 3)} | right kind {t[:, 0, 1].mean():.0%} -> {t[:, i, 1].mean():.0%} | gain {d.mean():+.3f} +- {se:.3f} bits")
            out[f"{name} {lo}-{hi}"] = dict(n=len(S), gain=round(float(d.mean()), 4), se=round(se, 4), beta=B[i], right=[round(float(t[:, 0, 1].mean()), 3), round(float(t[:, i, 1].mean()), 3)])
    if a.tune:
        out["all"] = overall(X, everybody, B[pick], careful)
        k = out["in the library 60-130"]
        out["passes"] = bool(k["gain"] >= 2 * k["se"] and out["all"]["elimination 60-130"]["check_better_by"] >= 0)
        print("PASSES" if out["passes"] else "DOES NOT PASS", "(in the library, moves 60-130: at least 2 SE; all opponents: not worse)")
        from safe_file import write_json
        write_json(ROOT / "build/mainline/expectation-check.json", out)
    return out


def selftest():
    import torch
    torch.set_num_threads(8)
    H = HM.games("eval")
    a = argparse.Namespace(file=ROOT / "build/review-1223/expect-test.npz", split="eval", model=str(HM.BASE), device="cpu", items=2, fit=5, free=3, seed=1, belief=False, threads=4)
    X = collect(a, H[:40])
    for x in X:
        assert (((1 << x["kinds"].astype(int)) & x["mask"]) != 0).all() and (((1 << x["truth"].astype(int)) & x["mask"]) != 0).all(), "a layout contradicts the record"
        assert np.isfinite(x["story"]).all() and (x["story"] < 0).all() and x["moves"] > 5
    e = dict(known=np.array([True, True, False]), weight=np.ones(3), story=np.array([-10., -14., -9.]), kinds=np.array([[0, 1], [2, 3], [4, 5]]), truth=np.array([0, 1]), mask=np.array([63, 63]))
    assert loss(e, 0)[1] < loss(e, 1)[1] and loss(e, 1, gate=0.0)[1] < .1
    from junqi import judge                                                  # red line 4: another true layout of the enemy, same record -> same stories
    from junqi.search import information_state, sample_worlds
    h = H[3]
    r = np.random.default_rng(3)
    g = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=1)
    for x in h["actions"][:70]:
        g.step(int(x), canonical=True)
    v = int(g.turn)
    other = sample_worlds(information_state(g, 256), 1, r).games[0]
    h2 = dict(h, layouts=np.asarray(judge.record(other)["layouts"], np.uint8))
    L, use = library(HM.games("train")[:400])
    net = HM.load(HM.BASE, "cpu")
    one, two = (item(z, v, (v + 1) % 4, 70, L, use, net, a, np.random.default_rng(9)) for z in (h, h2))
    assert (h2["layouts"][(v + 1) % 4] != h["layouts"][(v + 1) % 4]).any() and np.array_equal(one["kinds"], two["kinds"]) and np.allclose(one["story"], two["story"], atol=1e-3)
    print("selftest ok:", len(X), "items; same stories when only the hidden pieces differ")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("collect", "judge", "selftest"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--split", choices=("eval", "train", "net"), default="eval")
    ap.add_argument("--model", default=str(HUMAN))
    ap.add_argument("--tune")
    ap.add_argument("--items", type=int, default=320)
    ap.add_argument("--fit", type=int, default=256)
    ap.add_argument("--free", type=int, default=64)
    ap.add_argument("--seed", type=int, default=231000)
    ap.add_argument("--belief", action="store_true", help="also store boards of belief v4")
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    dict(collect=lambda: collect(a), judge=lambda: judge_(a), selftest=selftest)[a.mode]()

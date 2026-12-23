"""Guess hidden pieces by tolerant matching against known human layouts, combined with the policy network's read-out (CPU only).

usage: library_guess.py extract | score      (PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build)
Positions and read-out: build/tactics/ident.npz (identity_probe.py --dump, held-out human games). The library holds only layouts of
training games, weighted by how many of those games used them; a held-out layout is in it only if somebody also used it elsewhere.
extract  candidates of all 25 starting squares of each enemy seat, dead pieces included, from the mover's own information.
score    matching  every library layout is scored by the squares that contradict it (each costs BETA nats, so one swap does not kill it)
         in?       a small model estimates from public quantities whether this opponent is in the library at all
         combined  in? x matching + (1 - in?) x read-out
         The in? model is fitted on four fifths of the held-out games and scored on the rest, in turn. SE clustered by game.
"""
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
IDENT, OUT = "build/tactics/ident.npz", "build/tactics/library_masks.npz"
BETA = 2.5
GROUP = np.array([0, 1, 1, 1, 2, 2, 3, 3, 3, 4, 5, 6])


def work(job):
    import human_games
    from junqi import judge
    from junqi.search import build_constraints, information_state
    global EV
    if "EV" not in globals():
        EV = human_games.load("eval")
    gi, plies = job
    h, out = EV[gi], []
    g = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=-1)
    for ply, a in enumerate(h["actions"]):
        if ply in plies:
            m = int(g.turn)
            dom = np.asarray(build_constraints(information_state(g, 256)).domains).reshape(4, 25)
            for s in ((m + 1) % 4, (m + 3) % 4):
                assert all(int(dom[s, k]) >> int(h["layouts"][s, k]) & 1 for k in range(25)), "truth ruled out"
                out.append((gi, ply, (s - m) % 4, dom[s].astype(np.int64), h["layouts"][s].astype(np.int64)))
        g.step(int(a))
    return out


def extract():
    z = np.load(IDENT)
    jobs = {}
    for g, p in zip(z["g"], z["ply"]):
        jobs.setdefault(int(g), set()).add(int(p))
    t0 = time.time()
    with Pool(12) as pool:
        rows = [r for part in pool.map(work, sorted(jobs.items()), chunksize=4) for r in part]
    np.savez(OUT, g=[r[0] for r in rows], ply=[r[1] for r in rows], rel=[r[2] for r in rows], mask=np.stack([r[3] for r in rows]),
             truth=np.stack([r[4] for r in rows]))
    print("seats", len(rows), "seconds", round(time.time() - t0))


def score():
    import human_games
    z, w = np.load(IDENT), np.load(OUT)
    count = Counter(tuple(map(int, x)) for h in human_games.load("train") for x in h["layouts"])
    L, n = np.array(list(count)), np.array(list(count.values()), float)
    bits, one = 1 << L, np.eye(12)[L]
    slot = np.tensordot(n, one, 1) + 0.5
    slot /= slot.sum(1, keepdims=True)
    seat_of = {(int(a), int(b), int(c)): i for i, (a, b, c) in enumerate(zip(w["g"], w["ply"], w["rel"]))}
    M = w["mask"]
    soft, feat, near = np.zeros((len(M), 25, 12)), np.zeros((len(M), 6)), np.zeros(len(M), int)
    for i, m in enumerate(M):
        bad = ((bits & m) == 0).sum(1)
        q = np.log(n) - BETA * bad
        q = np.exp(q - q.max())
        q /= q.sum()
        soft[i] = np.tensordot(q, one, 1)
        allowed = (m[:, None] >> np.arange(12)) & 1
        info = -np.log2((slot * allowed).sum(1)).sum()     # how much the public record has already ruled out
        fits = n[bad == 0].sum()
        feat[i] = [bad.min(), np.log1p(fits), info, np.log2(n.sum()) - info - np.log2(max(fits, .3)), q.max(), (bad == 2).sum() ** .5]
        near[i] = (L != w["truth"][i]).sum(1).min()
    use = np.flatnonzero(z["rel"] % 2 == 1)
    si = np.array([seat_of[(int(z["g"][j]), int(z["ply"][j]), int(z["rel"][j]))] for j in use])
    # starting square of each open piece: cell id within the seat -> deployment index
    import junqi_four_dark as jf
    order = np.asarray(jf.board()["deployment_cells"][0]) % 30
    index = {int(c): k for k, c in enumerate(order)}
    sq = np.array([index[int(x)] for x in z["z"][use]])
    k, game, ply = z["k"][use], z["g"][use], z["ply"][use]
    assert (w["truth"][si, sq] == k).all(), "piece and square do not match"
    allowed = (z["s"][use][:, None] >> np.arange(12)) & 1
    norm = lambda p: p / p.sum(1, keepdims=True)
    lib, read, habit = norm(soft[si, sq] * allowed + 1e-4 * slot[sq] * allowed + 1e-12), z["mlp"][use], z["habits"][use]
    x = np.c_[feat, feat[:, 0] * feat[:, 2], np.minimum(w["ply"], 300) / 100]
    x = np.c_[(x - x.mean(0)) / x.std(0), np.ones(len(x))]
    y, gate = (near <= 2).astype(float), np.zeros(len(x))
    fold = w["g"] % 5
    for f in range(5):
        a, b = fold != f, np.zeros(x.shape[1])
        for _ in range(30):
            p = 1 / (1 + np.exp(-x[a] @ b))
            b += np.linalg.solve((x[a] * (p * (1 - p))[:, None]).T @ x[a] + 1e-1 * np.eye(len(b)), x[a].T @ (y[a] - p) - 1e-1 * b)
        gate[fold == f] = 1 / (1 + np.exp(-x[fold == f] @ b))
    P = dict(habits=habit, readout=read, matching=lib, combined=gate[si][:, None] * lib + (1 - gate[si][:, None]) * read)
    role = lambda p: np.stack([p[:, GROUP == r].sum(1) for r in range(7)], 1)
    print("in the library (at most one swap): %.0f%% of enemy seats; the estimate says %.0f%% on average" % (100 * y.mean(), 100 * gate.mean()))
    for lo, hi in ((0, .1), (.1, .3), (.3, .6), (.6, .9), (.9, 1.01)):
        u = (gate >= lo) & (gate < hi)
        if u.any():
            print(f"   estimate {lo:.1f}-{min(hi, 1):.1f}: {u.sum():5d} seats, really in the library {100 * y[u].mean():.0f}%")
    ug = np.unique(game)
    boot = np.random.default_rng(0).integers(len(ug), size=(400, len(ug)))
    at = np.searchsorted(ug, game)
    for lo, hi in ((8, 60), (60, 130), (130, 200), (200, 9999)):
        for who, sel in (("all", np.ones(len(use), bool)), ("in library", near[si] <= 2), ("not in it", near[si] > 2)):
            u = (ply >= lo) & (ply < hi) & sel
            line = f"ply {lo}-{hi} {who:<10} pieces {u.sum():6d} |"
            for name, p in P.items():
                r = role(p[u])
                ok, sure = r.argmax(1) == GROUP[k[u]], r.max(1) >= .8
                s, c = np.bincount(at[u], ok, len(ug)), np.bincount(at[u], minlength=len(ug))
                se = (s[boot].sum(1) / np.maximum(c[boot].sum(1), 1)).std()
                b = -np.log2(np.maximum(p[u][np.arange(u.sum()), k[u]], 1e-9)).mean()
                line += f" {name} {ok.mean():.2f}+-{se:.2f} ({b:.2f} bits, sure {100 * sure.mean():.0f}% right {100 * ok[sure].mean() if sure.any() else 0:.0f}%) |"
            print(line)


if __name__ == "__main__":
    dict(extract=extract, score=score)[sys.argv[1]]()

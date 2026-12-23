"""The guesser for whole games: every opponent is matched against the library after each of his moves, his moves are checked against what a person holding each layout would have done,
and boards are drawn from what is left (LAYOUT-library-matching). Same signature as junqi.search.sample_worlds; reads only the mover's own information.

usage: library_match.py fit                                            CPU: the "is he in the library?" estimate from build/review-1223/ex-train.npz
       library_match.py selftest                                       CPU, about a minute
Layouts that contradict the record are dropped at every move. About every fourth own turn, for both enemies, the KEEP layouts with the best "story" (tests/p3b/expectation.py)
stay in the pool, NEW others that still fit join it, and the network is asked, in one call, about the moves that are new to each. The partner is only matched by the facts.
Each board: with the chance that he is in the library one layout of the pool, weighted by use x exp(BETA x story); else he is a stranger: half of the time setup
habits, half of the time today's belief network. Pieces that would contradict the record are repaired by DeepJunqi's solver, and every board is replayed.
known=True: we know that everybody plays a layout of the library, no doubt is applied as long as one fits.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/p3b"), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
import expectation as E  # noqa: E402

BETA, KEEP, NEW, FREE, EVERY, REPAIR = 0.7, 40, 24, 8, 14, 1e-3   # EVERY: moves of all seats between two updates of the stories
GATE = ROOT / "data/derived/human-move/gate.json"


class Beside:
    """A second policy network whose questions are merged like those of the SharedPolicy it stands beside."""

    def __init__(self, shared, policy):
        from junqi.concurrent_search import SharedPolicy
        self.shared, self.policy, self.twin = shared, policy, SharedPolicy(policy)

    def predict(self, obs, ids, off):
        from junqi.agent import fit_history
        slot = getattr(self.shared._local, "slot", None)
        if slot is None:
            return self.policy.predict(obs, ids, off)
        obs = fit_history(obs, self.policy.history_length)
        return self.shared._submit(slot, ("policy", "~people", *sorted(obs)), len(off) - 1, (obs, np.asarray(ids), np.asarray(off)), self.twin._forward)


class LibraryMatch:
    def __init__(self, people, library, use=None, belief=None, known=False, beta=BETA, first_ply=24):
        from guess_sampler import habits
        self.people, self.belief, self.known, self.beta, self.first_ply = people, belief, known, beta, first_ply
        self.L = np.asarray(library, np.int64)
        self.use = np.ones(len(self.L)) if use is None else np.asarray(use, float)
        self.habit, self.memory, self.last = habits(self.L), {}, {}
        self.gate = {k: np.array(v) for k, v in json.load(open(GATE, encoding="utf-8")).items()}

    def pools(self, s, c, r):
        """{seat: (indices or habit layouts, stories)} updated by the moves since the last call; one replay serves all seats."""
        from junqi import CELLS, judge, transform_action
        from junqi.agent import select_rows
        from junqi.search import INVENTORY, _initial_assignment, _sample_layout, replay_world
        key = (s.seat, s.first, np.asarray(s.layout).tobytes(), np.asarray(s.actions[:8]).tobytes())
        old = self.memory.pop(key, {})
        dom = [int(d) for d in c.domains]
        prior = np.tile(self.habit, (4, 1)) / np.maximum(np.asarray(INVENTORY, float), 1) + 1e-9
        base, now, worlds, who = _initial_assignment(c), {}, [], []
        n = len(s.actions)
        for q in range(4):
            if q == s.seat:
                continue
            m = np.array(dom[25 * q:25 * q + 25])
            fits = ((((1 << self.L) & m) != 0).all(1)) & (self.use > 0)
            had = old.get(q, dict(known={}, free=[]))
            pool = {i: v for i, v in had["known"].items() if fits[i]}
            free = [z for z in had["free"] if all((1 << int(k)) & int(d) for k, d in zip(z[0], m))]
            left = np.setdiff1d(np.flatnonzero(fits), np.fromiter(pool, int, len(pool)))
            due = n >= self.first_ply and (n - had.get("at", -99) >= EVERY or (not pool and len(left)))
            if due:
                if len(pool) > KEEP:
                    best = sorted(pool, key=lambda i: -(np.log(self.use[i]) + self.beta * pool[i][0]))[:KEEP]
                    pool = {i: pool[i] for i in best}
                if len(left):
                    w = self.use[left] / self.use[left].sum()
                    pool.update({int(i): (0.0, 0) for i in r.choice(left, min(KEEP + NEW - len(pool), len(left)), replace=False, p=w)})
                while not self.known and len(free) < FREE:                   # layouts of strangers, only needed for the doubt
                    y = _sample_layout(base, r, prior)
                    if y is None:
                        break
                    free.append((np.asarray(y).reshape(4, 25)[q].astype(np.int64), (0.0, 0)))
            now[q] = dict(known=pool, free=free, n_fit=int(fits.sum()), mass=float(self.use[fits].sum() / self.use.sum()), at=n if due else had.get("at", -99))
            if not due or q == (s.seat + 2) % 4:
                continue
            for kind, z in [(("known", i), self.L[i]) for i in pool] + [(("free", i), f[0]) for i, f in enumerate(free)]:
                c.domains = [1 << int(z[j - 25 * q]) if 25 * q <= j < 25 * q + 25 else d for j, d in enumerate(dom)]
                y = _sample_layout(_initial_assignment(c), r, prior)
                if y is None or replay_world(s, y) is None:                  # no whole board found with it: it cannot be weighed, so it is not used
                    now[q]["known"].pop(kind[1], None) if kind[0] == "known" else None
                    continue
                worlds.append(np.asarray(y).reshape(4, 25)), who.append((q, *kind))
        c.domains = dom
        if worlds:
            seat_of = np.array([w[0] for w in who])
            total = np.array([(now[q]["known"][i] if k == "known" else now[q]["free"][i][1])[0] for q, k, i in who])
            done = np.array([(now[q]["known"][i] if k == "known" else now[q]["free"][i][1])[1] for q, k, i in who])
            b = judge.batch_from_games([judge.game_from_layouts(w, first=s.first, allow_pass=True, direction=1) for w in worlds])
            g = judge.game_from_layouts(worlds[0], first=s.first, allow_pass=True, direction=1)
            O, I, F, R, A = [], [], [], [], []
            for t, a in enumerate(s.actions):
                a, q = int(a), int(g.turn)
                rows = np.flatnonzero((seat_of == q) & (done <= t)) if a <= CELLS * CELLS else ()
                if len(rows):
                    obs = b.observe(history_limit=256, canonical=True)
                    ids, off = b.legal_actions(canonical=True)
                    o, i, f = select_rows(obs, ids, off, rows)
                    O.append(o), I.append(i), F.append(np.diff(f)), R.append(rows), A.append(np.full(len(rows), int(transform_action(a, -q % 4))))
                g.step(a)
                b.step(np.full(len(worlds), a, np.int32))
            if O:                                                            # one question for all past moves
                rows, act, size = np.concatenate(R), np.concatenate(A), np.concatenate(F)
                o, ids, off = {k: np.concatenate([x[k] for x in O]) for k in O[0]}, np.concatenate(I), np.r_[0, np.cumsum(size)]
                for lo in range(0, len(rows), 1024):
                    q = slice(lo, lo + 1024)
                    pad, lg, _ = self.people.predict({k: v[q] for k, v in o.items()}, ids[off[lo]:off[min(lo + 1024, len(rows))]], off[lo:min(lo + 1024, len(rows)) + 1] - off[lo])
                    lg, hit = np.asarray(lg, float), pad == act[q][:, None]
                    lg = lg - lg.max(1, keepdims=True)
                    np.add.at(total, rows[q], np.where(hit.any(1), np.where(hit, lg, 0).sum(1) - np.log(np.exp(lg).sum(1)), -20.0))
            for (q, k, i), v in zip(who, total):
                if k == "known":
                    now[q]["known"][i] = (float(v), n)
                else:
                    now[q]["free"][i] = (now[q]["free"][i][0], (float(v), n))
        if len(self.memory) > 400:
            self.memory.pop(next(iter(self.memory)))
        self.memory[key] = now
        return now

    def chance(self, p, ply):
        """Chance that this seat plays a layout of the library."""
        if not p["known"]:
            return 0.0
        if self.known:
            return 1.0
        k, f = [v[0] for v in p["known"].values()], [v[1][0] for v in p["free"]]
        x = dict(known=np.r_[np.ones(len(k), bool), np.zeros(len(f), bool)], story=np.array(k + f), n_fit=p["n_fit"], mass=p["mass"], ply=ply)
        return float(1 / (1 + np.exp(-((E.signs(x, self.beta) - self.gate["mu"]) / self.gate["sd"]) @ self.gate["b"])))

    def __call__(self, state, count, rng, *, max_attempts=None):
        from junqi.search import INVENTORY, WorldSample, _fill_rule_worlds, _initial_assignment, _sample_layout, build_constraints
        assert state.direction == 1, "clockwise games only"
        c = build_constraints(state)
        P = self.pools(state, c, rng)
        initial, stock = _initial_assignment(c), np.maximum(np.asarray(INVENTORY, float), 1)
        sure = {q: self.chance(p, len(state.actions)) for q, p in P.items()}
        self.last = dict(chance=sure, left={q: p["n_fit"] for q, p in P.items()})
        pick = {}
        for q, p in P.items():
            if p["known"]:
                i = np.fromiter(p["known"], int)
                w = np.log(self.use[i]) + self.beta * np.array([p["known"][k][0] for k in i])
                w = np.exp(w - w.max())
                pick[q] = (i, w / w.sum())
        kinds = {q: np.where(rng.random(count) < sure[q], 0, np.where(rng.random(count) < 0.5, 1, 2)) for q in P}   # 0 library, 1 habits, 2 belief network
        need = [k for k in range(count) if self.belief is not None and any(kinds[q][k] == 2 for q in P)]
        from junqi import judge
        guess = dict(zip(need, [np.asarray(judge.record(g)["layouts"]) for g in self.belief(state, len(need), rng).games])) if need else {}
        out, limit, k = WorldSample([], 0, 0, 0), 4 * count if max_attempts is None else max_attempts, 0
        while len(out.games) < count and out.attempts < limit:
            w = np.tile(self.habit, (4, 1)) / stock + 1e-9
            for q in P:
                z = kinds[q][k % count]
                y = self.L[rng.choice(pick[q][0], p=pick[q][1])] if z == 0 else guess[k % count][q] if z == 2 and k % count in guess else None
                if y is not None:
                    w[25 * q:25 * q + 25] = np.eye(12)[np.asarray(y, int)] + REPAIR * self.habit
            out.record(state, _sample_layout(initial, rng, w))
            k += 1
        out.fallback = _fill_rule_worlds(state, initial, out, count, rng)
        return out


def fit():
    from safe_file import write_json
    T = list(np.load(ROOT / "build/review-1223/ex-train.npz", allow_pickle=True)["items"])
    g = E.fit_gate(T, BETA)
    mu, sd, b = (dict(zip(g.__code__.co_freevars, (c.cell_contents for c in g.__closure__)))[k] for k in ("mu", "sd", "b"))
    write_json(GATE, dict(mu=mu.tolist(), sd=sd.tolist(), b=b.tolist()))
    print("written", GATE.name, np.round(b, 2))


def selftest():
    """Boards fit the record, hidden truth has no influence, stories agree with expectation.py, memory from move to move changes nothing, and matching beats rule boards."""
    from junqi import judge
    from junqi.search import _initial_assignment, _sample_layout, build_constraints, information_state, sample_worlds
    import search_match as S
    net = S.StandIn()
    lib = np.unique(np.asarray(json.load(open(ROOT / "data/derived/layouts-dj/human-train.json", encoding="utf-8"))["layouts"], np.int64), axis=0)[:3000]
    r = np.random.default_rng(5)
    H, right = pickle_games()[:6], []
    for h in H:
        L = np.concatenate([lib, np.asarray(h["layouts"], np.int64)])
        L = np.unique(L, axis=0)
        small = LibraryMatch(net, L, known=True)
        g = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=1)
        asked = 0
        for t, a in enumerate(h["actions"][:170]):
            if int(g.turn) == 1 and t % 32 < 4 and t >= 60:
                s = information_state(g, 256)
                out = small(s, 4, np.random.default_rng(t))
                assert len(out.games) == 4 and out.rejected == 0
                other = sample_worlds(s, 1, r).games[0]
                fresh, twin = LibraryMatch(net, L, known=True), LibraryMatch(net, L, known=True)
                x = [[judge.record(z)["layouts"].tobytes() for z in m(st, 4, np.random.default_rng(t)).games] for m, st in ((fresh, s), (twin, information_state(other, 256)))]
                assert x[0] == x[1], "hidden pieces changed the boards"
                q = (int(s.seat) + 1) % 4
                can = dict(h, actions=np.array(canonical(h, t)))
                for i, (v, n) in list(small.memory[next(iter(small.memory))][q]["known"].items())[:1]:
                    k = build_constraints(s)
                    k.domains = [1 << int(L[i][j - 25 * q]) if 25 * q <= j < 25 * q + 25 else int(d) for j, d in enumerate(k.domains)]
                    w = np.asarray(_sample_layout(_initial_assignment(k), r, None)).reshape(4, 25)
                    assert abs(E.stories(net, [w], can, q, t)[0][0] - v) < 0.05 * max(1, abs(v)), (E.stories(net, [w], can, q, t)[0][0], v)
                truth = np.asarray(h["layouts"])
                foe = [25 * f + j for f in (0, 2) for j in range(25)]
                right.append([np.mean([np.asarray(judge.record(z)["layouts"]).reshape(-1)[foe] == truth.reshape(-1)[foe] for z in v.games]) for v in (out, sample_worlds(s, 4, r))])
                asked += 1
            g.step(int(a))
        assert asked >= 2, asked
    m = np.mean(right, 0)
    assert m[0] > m[1] + .1, m
    print("selftest ok: enemy pieces right on the drawn boards", round(float(m[0]), 2), "against", round(float(m[1]), 2), "for rule boards; no hidden truth used")


def pickle_games():
    import pickle
    return pickle.load(open(ROOT / "build/review-1223/net-games.pkl", "rb"))


def canonical(h, upto):
    from junqi import SEATS, judge, transform_action
    g, out = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=1), []
    for a in h["actions"][:upto]:
        out.append(int(transform_action(int(a), -int(g.turn) % SEATS)))
        g.step(int(a))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("fit", "selftest"))
    dict(fit=fit, selftest=selftest)[ap.parse_args().mode]()

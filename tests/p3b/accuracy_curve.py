"""How accurate must guesses about hidden pieces be before search gains? (diagnostic: uses the judge's truth, never a player)

usage: accuracy_curve.py <checkpoint> --out FILE.jsonl [--games 250] [--seed 101000] [--minutes 60] | --summary FILE
(PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build, TORCH_BLAS_PREFER_HIPBLASLT=0, TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1)
Each seat is dealt a human-train layout with chance 1/4 (a layout library would know it) and otherwise one of human-eval-clean.json.
Positions: greedy self-play, decisions where a top-8 move attacks a piece of uncertain
identity. DeepJunqi's 24-ply search (8 candidates, 8 worlds) runs on worlds of different quality: in arm q each open piece of the other
three seats is set to its true kind with probability q, independently per world, and the rest is sampled by the rules. q = 0 is today's
rule search, q = 1 the true board (positive control). "right" is the share of open living enemy pieces that the worlds actually got
right, so a real guesser can be placed on the same axis. Arm "key": only marshals, corps commanders and bombs are true. Arm "v4":
worlds from DeepJunqi's belief network, a real guesser whose errors are confident and correlated. Arm "contact": only pieces that can be
attacked by us, or can attack us, within one move are true. "ARM@KL" searches with network_kl KL instead of 0.05. Every changed move is played out to the real end against the network's own move.
Score per position = 0 if search keeps the network's move, else that difference (scale -1 .. 1); SE clustered by game.
--arms runs other arms on the same positions (the choice of positions does not depend on the arms), into a new file; --sampler
--known 1 deals every seat from the library (what is possible against opponents whose layout we know). The summary also splits plies
below and from 130 on. --sampler module:factory adds arm "guess": factory() returns a sampler with the signature of junqi.search.sample_worlds.
Rule, fixed before the run: arm "1" must be >= 3 SE above 0 per position, else NO DECISION; an arm gains if it is >= 2 SE above 0.
Limit: in the share arms errors are independent; real ones are not, so the needed accuracy read from them is a lower bound.
"""
import argparse
import importlib
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
ARMS = ("0", "0.4", "0.7", "key", "v4", "1")
KEY = (7, 8, 10)  # corps commander, marshal, bomb
V4 = "D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-belief-v4-best.pt"


def contact(state, constraints):
    """Pieces of the other team that we can attack, or that can attack us, within one move, as far as the public record allows."""
    from junqi import CELLS, position_moves
    owners = np.asarray(state.owners[-1], np.int16)
    at = np.asarray(constraints.piece_at)
    absolute = lambda seat: position_moves(owners, seat)
    ours = np.flatnonzero((owners >= 0) & (owners % 2 == state.seat % 2))
    plain, sapper = absolute(state.seat)
    own_kind = {int(c): int(constraints.domains[at[c]]) for c in np.flatnonzero(owners == state.seat)}
    hit = np.zeros(CELLS, bool)
    for c, kind in own_kind.items():
        if not kind & (1 << 9 | 1 << 11):
            hit |= (sapper if kind == 1 else plain)[c]
    out = {int(at[c]) for c in np.flatnonzero(hit & (owners >= 0) & (owners % 2 != state.seat % 2))}
    for seat in ((state.seat + 1) % 4, (state.seat + 3) % 4):
        plain, sapper = absolute(seat)
        for c in np.flatnonzero(owners == seat):
            kind = int(constraints.domains[at[c]])
            if kind & ~(1 << 9 | 1 << 11) and (sapper if kind & 1 else plain)[c][ours].any():
                out.add(int(at[c]))
    return out


class Partial:
    """World sampler with the signature of junqi.search.sample_worlds; some open pieces are taken from the truth."""

    def __init__(self, arm, layouts):
        self.arm, self.layouts = arm, layouts

    def __call__(self, state, count, rng, *, max_attempts=None):
        from junqi.search import WorldSample, _initial_assignment, _sample_layout, build_constraints
        truth = np.asarray(self.layouts).reshape(-1)
        out, base = WorldSample([], 0, 0, 0), build_constraints(state)
        full = [int(d) for d in base.domains]
        open_ = [i for i, d in enumerate(full) if d & (d - 1)]
        near = contact(state, base) if self.arm == "contact" else ()
        for _ in range(4 * count):
            if len(out.games) == count:
                break
            if self.arm == "key":
                known = {i for i in open_ if truth[i] in KEY}
            elif self.arm == "contact":
                known = near
            else:
                known = {i for i, r in zip(open_, rng.random(len(open_))) if r < float(self.arm)}
            base.domains = [1 << int(truth[i]) if i in known else d for i, d in enumerate(full)]
            out.record(state, _sample_layout(_initial_assignment(base), rng, None))
        return out


class Measured:
    """Wraps a sampler for one position and records which share of the open living enemy pieces its worlds got right (all, and key pieces)."""

    def __init__(self, sampler, truth, foe):
        self.sampler, self.truth, self.foe, self.right = sampler, truth, foe, [None, None]

    def __call__(self, state, count, rng, *, max_attempts=None):
        from junqi import judge
        out = self.sampler(state, count, rng)
        k = np.array([np.asarray(judge.record(g)["layouts"]).reshape(-1)[self.foe] for g in out.games]).reshape(-1, len(self.foe))
        same = k == self.truth[self.foe]
        key = np.isin(self.truth[self.foe], KEY)
        self.right = [round(float(same.mean()), 3) if same.size else None, round(float(same[:, key].mean()), 3) if same[:, key].size else None]
        return out


def summary(rows):
    games = {g: i for i, g in enumerate(sorted({r["game"] for r in rows}))}
    idx = np.array([games[r["game"]] for r in rows])
    boot = np.random.default_rng(0).integers(len(games), size=(2000, len(games)))
    n = np.bincount(idx, minlength=len(games))

    def est(v, use=None):
        use = np.ones(len(rows), bool) if use is None else use
        s, m = np.bincount(idx[use], v[use], len(games)), np.bincount(idx[use], minlength=len(games))
        return [round(float(v[use].mean()), 4), round(float((s[boot].sum(1) / np.maximum(m[boot].sum(1), 1)).std()), 4)]
    out = dict(positions=len(rows), games=len(games), arms={})
    for q in rows[0]["right"]:
        d = np.array([r["diff"].get(q, 0.0) for r in rows])
        ch = np.array([q in r["diff"] for r in rows])
        right = [np.mean([r["right"][q][j] for r in rows if r["right"][q][j] is not None] or [np.nan]) for j in (0, 1)]
        out["arms"][q] = dict(right=round(float(right[0]), 3), right_key=round(float(right[1]), 3),
                                   per_position=est(d), changed=round(float(ch.mean()), 3), per_changed=est(d, ch) if ch.sum() > 1 else None)
        late = np.array([r["ply"] >= 130 for r in rows])
        for name, use in (("below_130", ~late), ("from_130", late)):
            if use.sum() > 1:
                hit = [r["right"][q][0] for r, u in zip(rows, use) if u and r["right"][q][0] is not None]
                out["arms"][q][name] = dict(n=int(use.sum()), right=round(float(np.mean(hit)), 3) if hit else None, per_position=est(d, use))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--summary")
    ap.add_argument("--games", type=int, default=250)
    ap.add_argument("--seed", type=int, default=101000)
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--every", type=int, default=11)
    ap.add_argument("--arms", nargs="+")
    ap.add_argument("--known", type=float, default=0.25, help="chance that a seat plays a library layout")
    ap.add_argument("--sampler", help="module:factory for arm 'guess'")
    a = ap.parse_args()
    global ARMS
    ARMS = tuple(a.arms or ARMS)
    read = lambda f: [json.loads(x) for x in open(f, encoding="utf-8")] if Path(f).exists() else []
    if a.summary:
        return print(json.dumps(summary(read(a.summary)), indent=1))
    from junqi import judge
    from junqi.agent import CheckpointPolicy
    from junqi.concurrent_search import SharedPolicy
    from junqi.search import BeliefSampler, SearchPolicy, _combat_strata, build_constraints, information_state
    from plan_search import DEPTH, PLAN, selfplay, simulate
    t0 = time.time()
    net = CheckpointPolicy(a.checkpoint, "cuda", True, temperature=0.0, precision="bf16")
    shared, root = SharedPolicy(net), SearchPolicy(net, greedy=True)
    kind = {q: q.split("@")[0] for q in ARMS}
    fixed = {}
    if "v4" in kind.values():
        fixed["v4"] = BeliefSampler.load(V4, "cuda", precision="bf16")
    if "guess" in kind.values():
        module, factory = a.sampler.split(":")
        fixed["guess"] = getattr(importlib.import_module(module), factory)()

    def job(q, state, truth, foe, rng):
        """One search: (arm's move, share of pieces right). Runs in its own thread; the network calls of all threads are merged."""
        worlds = Measured(fixed.get(kind[q]) or Partial(kind[q], truth), truth.reshape(-1), foe)
        kl = float(q.split("@")[1]) if "@" in q else 0.05
        p, _ = SearchPolicy(shared, depth=DEPTH, max_candidates=8, prior_floor=0.01, worlds=8, rollouts=64, greedy=True, belief=worlds,
                            network_kl=kl).distribution(state, rng)
        return int(state.step_actions[int(np.argmax(p))]), worlds.right
    lib, new_ = (np.asarray(json.load(open(f"D:/junqi-lab/data/derived/layouts-dj/{n}.json", encoding="utf-8"))["layouts"], np.uint8)
                 for n in ("human-train", "human-eval-clean"))

    def deal(s):
        r = np.random.default_rng(s)
        known = r.random(4) < a.known
        return np.stack([lib[r.integers(len(lib))] if k else new_[r.integers(len(new_))] for k in known]), known.tolist()
    rows = read(a.out)
    before = len(rows)
    done = {r["game"] for r in rows}
    seeds = [s for s in range(a.seed, a.seed + a.games) if s not in done]
    spent = 0.0
    for lo in range(0, len(seeds), 10):
        if time.time() - t0 > 60 * a.minutes:
            break
        part = seeds[lo:lo + 10]
        dealt = [deal(s) for s in part]
        deals = [x for x, _ in dealt]
        new, jobs, ask = [], [], []
        for s, (cards, known), line in zip(part, dealt, selfplay(net, deals, [s % 4 for s in part])):
            g, rng = judge.game_from_layouts(cards, first=s % 4, allow_pass=True, direction=1), np.random.default_rng([s, 5])
            truth = np.asarray(judge.record(g)["layouts"], np.uint8)
            wait = int(rng.integers(a.every))
            for ply, act in enumerate(line):
                wait -= 1
                if wait <= 0 and not g.done:
                    state = information_state(g, 256)
                    lp, _ = root._root(state, None)
                    if len(lp) > 1 and _combat_strata(state, np.asarray(state.step_actions)[np.argsort(-lp)[:8]]):
                        wait = a.every
                        own = int(state.step_actions[int(np.argmax(lp))])
                        c = build_constraints(state)
                        foe = [int(i) for i in c.piece_at if i >= 0 and (i // 25) % 2 != state.seat % 2 and int(c.domains[i]) & (int(c.domains[i]) - 1)]
                        ask += [(len(new), q, state, truth, foe, own, judge.record(g)) for q in ARMS]
                        new.append(dict(game=s, ply=ply, seat=int(g.turn), known=known, diff={}, right={}))
                g.step(int(act), canonical=True)
        t = time.time()
        found = shared.run([lambda x=x: job(x[1], *x[2:5], np.random.default_rng([new[x[0]]["game"], new[x[0]]["ply"], 3])) for x in ask], 48)
        spent += time.time() - t
        moves = {}
        for (i, q, state, _, _, own, copy), (m, right) in zip(ask, found):
            new[i]["right"][q] = right
            if m != own:
                moves.setdefault(i, (own, state, copy, {}))[3].setdefault(m, []).append(q)
        for i, (own, state, copy, want) in moves.items():
            for move, arms in {own: [], **want}.items():
                jobs.append(dict(row=i, move=move, arms=arms, own=move == own, game=judge.replay(**copy), seat=state.seat, first=state.first))
        for k in range(0, len(jobs), 1024):  # each distinct move of a position is played out once and shared by the arms that chose it
            b = jobs[k:k + 1024]
            v, _, _ = simulate(net, [j["game"] for j in b], np.array([j["seat"] for j in b]), np.array([j["first"] for j in b]), 1, 5000,
                               np.array([j["move"] for j in b]), np.full((len(b), PLAN), -1, np.int64), np.zeros((len(b), PLAN), bool))
            for j, x in zip(b, v):
                j["value"] = float(x)
        ref = {j["row"]: j["value"] for j in jobs if j["own"]}
        for j in jobs:
            for q in j["arms"]:
                new[j["row"]]["diff"][q] = j["value"] - ref[j["row"]]
        with open(a.out, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in new)
        rows += new
        S = summary(rows)["arms"] if len({r["game"] for r in rows}) > 1 else {}
        print(lo + len(part), "games", len(rows), "positions", round(time.time() - t0), "s", {q: (v["right"], *v["per_position"]) for q, v in S.items()},
              "s per search", round(spent / max(1, len(ask) and len(ARMS) * (len(rows) - before)), 3), flush=True)
    print(json.dumps(summary(rows), indent=1))


if __name__ == "__main__":
    main()

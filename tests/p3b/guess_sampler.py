"""World sampler from our best guess: known human layouts where the opponent seems to use one, else the network's own reading.

factory() -> object callable as (state, count, rng, *, max_attempts=None) -> junqi.search.WorldSample (same as sample_worlds)
usage: guess_sampler.py fit | families | check [--positions 60]      (PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build)
For every board and every other seat: with the estimated chance that this seat plays a library layout, one layout is drawn by how well it
fits the public record and preferred piece by piece; squares that contradict the record are repaired by DeepJunqi's constraint solver.
Otherwise the pieces are drawn from the read-out of the policy network (living pieces) and setup habits (dead ones). Every board is
replayed by replay_world, so it agrees with everything the mover has seen. Missing boards are filled by the rule sampler and counted.
Library of factory(): human-train.json, for games dealt from our layout files; human-eval-clean.json is never in it. That file was made
from ALL human games, so it holds the very layouts of the held-out human games: for tests on those games use factory_human_games(),
whose library has only the layouts of the training games (mirrored to clockwise play). Uses the mover's own information only.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[2]
READOUT, GATE = ROOT / "build/tactics/readout-djh1.npz", ROOT / "build/tactics/gate.npz"
LAYOUTS = ROOT / "data/derived/layouts-dj"
BETA, REPAIR = 2.5, 1e-3  # as in library_guess.py; weight of a repaired square relative to the matched kind


def pool(name):
    return np.unique(np.asarray(json.load(open(LAYOUTS / name, encoding="utf-8"))["layouts"], np.int64), axis=0)


def features(L, slot, m, ply):
    """Public quantities that tell whether a seat plays a library layout; also the match weights."""
    bad = (((1 << L) & m) == 0).sum(1)
    q = np.exp(-BETA * (bad - bad.min()))
    q /= q.sum()
    info = -np.log2((slot * ((m[:, None] >> np.arange(12)) & 1)).sum(1)).sum()
    fits = float((bad == 0).sum())
    f = [bad.min(), np.log1p(fits), info, np.log2(len(L)) - info - np.log2(max(fits, .3)), q.max(), (bad == 2).sum() ** .5]
    return np.array(f + [f[0] * f[2], min(ply, 300) / 100]), q


def habits(L):
    s = np.eye(12)[L].sum(0) + 0.5
    return s / s.sum(1, keepdims=True)


def fit():
    """The library estimate, fitted on held-out human games against the layouts of the other games."""
    import human_games
    w = np.load(ROOT / "build/tactics/library_masks.npz")
    L = np.unique(np.concatenate([h["layouts"] for h in human_games.load("train")]).astype(np.int64), axis=0)
    s = habits(L)
    X = np.stack([features(L, s, m, p)[0] for m, p in zip(w["mask"], w["ply"])])
    y = np.array([(L != t).sum(1).min() <= 2 for t in w["truth"]], float)
    mean, std = X.mean(0), X.std(0)
    Z, b = np.c_[(X - mean) / std, np.ones(len(X))], np.zeros(X.shape[1] + 1)
    for _ in range(40):
        p = 1 / (1 + np.exp(-Z @ b))
        b += np.linalg.solve((Z * (p * (1 - p))[:, None]).T @ Z + .1 * np.eye(len(b)), Z.T @ (y - p) - .1 * b)
    np.savez(GATE, mean=mean, std=std, b=b)
    p = 1 / (1 + np.exp(-Z @ b))
    print("library", len(L), "seats", len(y), "in it %.2f" % y.mean(), "estimate for those in it / not: %.2f / %.2f" % (p[y == 1].mean(), p[y == 0].mean()))


def families():
    T, E = pool("human-train.json"), pool("human-eval-clean.json")
    d = np.array([(T != e).sum(1).min() for e in E])
    print("human-eval-clean layouts", len(E), "| nearest library layout differs in 0 / 2 / 3-4 / 5-6 / 7-10 / more squares: "
          + " / ".join(f"{100 * np.mean((d >= a) & (d <= b)):.1f}%" for a, b in ((0, 0), (1, 2), (3, 4), (5, 6), (7, 10), (11, 25))))


class GuessSampler:
    def __init__(self, checkpoint=None, device=None, library=None):
        from junqi import CELLS, transform_action
        from junqi.agent import CheckpointPolicy
        r = np.load(READOUT)
        device = device or os.environ.get("GUESS_DEVICE", "cuda")
        self.policy = CheckpointPolicy(checkpoint or str(r["checkpoint"]), device, True, temperature=0.0, precision="bf16" if device == "cuda" else "fp32")
        self.device, self.r, self.g = device, {k: r[k] for k in r.files if k != "checkpoint"}, dict(np.load(GATE))
        self.history_length = self.policy.history_length
        self.L = pool("human-train.json") if library is None else library
        self.slot = habits(self.L)
        self.rot = np.array([[int(transform_action(c * CELLS + (c + 1) % CELLS, s)) // CELLS for c in range(CELLS)] for s in range(4)])
        # the read-out was fitted on counterclockwise records: its setup habits are indexed by the left-right mirrored square
        self.mirror = np.array([5 * (c // 5) + 4 - c % 5 for c in range(30)])
        self.last = {}

    def read(self, state):
        """{piece: probabilities over kinds} for living open pieces of the other seats (piece = seat * 25 + starting slot)."""
        import torch
        from junqi.agent import fit_history, tensor_observation
        from junqi.search import build_constraints
        assert state.direction == 1, "clockwise games only"
        c = build_constraints(state)
        obs = fit_history({k: v[None] for k, v in state.observation.items()}, self.policy.history_length)
        t = tensor_observation(obs, self.device, include_capture_counts=True)
        with torch.inference_mode(), torch.autocast("cuda", torch.bfloat16, enabled=self.device == "cuda"):
            tok = self.policy.model._encode(t)[0, 1:].float().cpu().numpy()
        import junqi_four_dark as jf
        deploy = np.asarray(jf.board()["deployment_cells"])
        inv = np.asarray(obs["remaining_inventory"])[0].astype(float)
        sup = np.asarray(obs["piece_support"])[0].astype(np.int64)
        cells = [x for x in range(len(sup)) if c.piece_at[self.rot[state.seat][x]] >= 0 and c.piece_at[self.rot[state.seat][x]] // 25 != state.seat
                 and sup[x] & (sup[x] - 1)]
        if not cells:
            return c, {}
        piece = np.array([c.piece_at[self.rot[state.seat][x]] for x in cells])
        mask = ((sup[cells][:, None] >> np.arange(12)) & 1).astype(bool)
        square = np.array([deploy[p // 25][p % 25] % 30 for p in piece])
        habit, every = self.r["habit"][self.mirror[square]], self.r["every"]
        base = mask * np.maximum(inv[(piece // 25 - state.seat) % 4], 1e-3) * (habit / habit.sum(1, keepdims=True)) / (every / every.sum())
        x = (tok[cells] - self.r["mu"]) / self.r["sd"]
        h = np.maximum(x @ self.r["0_weight"].T + self.r["0_bias"], 0)
        z = h @ self.r["3_weight"].T + self.r["3_bias"] + np.log(np.maximum(base / base.sum(1, keepdims=True), 1e-6))
        z = np.where(mask, z, -1e9)
        z = np.exp(z - z.max(1, keepdims=True))
        return c, dict(zip(piece.tolist(), z / z.sum(1, keepdims=True)))

    def __call__(self, state, count, rng, *, max_attempts=None):
        from junqi.search import INVENTORY, WorldSample, _fill_rule_worlds, _initial_assignment, _sample_layout
        c, seen = self.read(state)
        initial, stock = _initial_assignment(c), np.maximum(np.asarray(INVENTORY, float), 1)
        prior = np.tile(self.slot, (4, 1)) / stock + 1e-9
        for p, q in seen.items():
            prior[p] = q / stock + 1e-6
        match, self.last = {}, {}
        for s in range(4):
            if s != state.seat:
                m = np.array(c.domains[25 * s:25 * s + 25], np.int64)
                f, q = features(self.L, self.slot, m, len(state.actions))
                g = 1 / (1 + np.exp(-np.r_[(f - self.g["mean"]) / self.g["std"], 1] @ self.g["b"]))
                match[s] = (g, q)
                self.last[s] = float(g)
        out, limit = WorldSample([], 0, 0, 0), 4 * count if max_attempts is None else max_attempts
        while len(out.games) < count and out.attempts < limit:
            w = prior.copy()
            for s, (g, q) in match.items():
                if rng.random() < g:
                    known = np.eye(12)[self.L[rng.choice(len(self.L), p=q)]]
                    w[25 * s:25 * s + 25] = known + REPAIR * self.slot
            out.record(state, _sample_layout(initial, rng, w))
        out.fallback = _fill_rule_worlds(state, initial, out, count, rng)
        return out


def factory():
    return GuessSampler()


def training_game_layouts():
    """Distinct layouts of the training split of the human games, as they look in clockwise play."""
    import human_games
    from junqi.agent import mirror_four_dark_openings
    X = np.stack([h["layouts"] for h in human_games.load("train")]).astype(np.uint8)
    M, _, _ = mirror_four_dark_openings(X.copy(), np.zeros(len(X), np.uint8), np.full((len(X), 1), -1, np.int32))
    return np.unique(np.asarray(M).reshape(-1, 25).astype(np.int64), axis=0)


def factory_human_games():
    return GuessSampler(library=training_game_layouts())


def check(n):
    """Self-play positions with known (library) and unknown seats: are the boards legal, and how often are they right?"""
    from junqi import judge
    from junqi.search import information_state, sample_worlds
    from plan_search import selfplay
    guess, rng = GuessSampler(), np.random.default_rng(5)
    T, E, G = pool("human-train.json"), pool("human-eval-clean.json"), np.array([0, 1, 1, 1, 2, 2, 3, 3, 3, 4, 5, 6])
    rows, t0, times = [], time.time(), []
    known = rng.random((n, 4)) < .5
    deals = [np.stack([(T if k else E)[rng.integers(len(T if k else E))] for k in x]).astype(np.uint8) for x in known]
    lines = selfplay(guess.policy, deals, [i % 4 for i in range(n)])
    for i in range(n):
        g = judge.game_from_layouts(deals[i], first=i % 4, allow_pass=True, direction=1)
        for a in lines[i][:min(int(rng.integers(60, 220)), len(lines[i]) - 1)]:
            g.step(a, canonical=True)
        s, b = information_state(g, 256), judge.snapshot(g)["board"]
        sup = np.asarray(judge.observe_for(g, int(g.turn), history_limit=1, canonical=False)["piece_support"]).astype(int)
        t = time.time()
        W = guess(s, 16, rng)
        times.append(time.time() - t)
        R = sample_worlds(s, 16, rng)
        for name, ws in (("guess", W), ("rules", R)):
            K = np.stack([judge.snapshot(x)["board"][:, 1] for x in ws.games])
            for seat in range(4):
                c = [x for x in np.flatnonzero(b[:, 0] == seat) if sup[x] & (sup[x] - 1)]
                if seat != int(g.turn) and c:
                    rows.append((name, bool(known[i][seat]), (G[K[:, c]] == G[b[c, 1]]).mean(), guess.last[seat], len(ws.games), ws.fallback))
    print("positions", len(times), "seconds per call of 16 boards %.2f" % np.mean(times), "total", round(time.time() - t0))
    for name in ("rules", "guess"):
        for k in (True, False):
            r = [x for x in rows if x[0] == name and x[1] == k]
            print(f"{name:<6} {'library layout' if k else 'unknown layout':<15} seats {len(r):4d} | pieces with the right role per board {np.mean([x[2] for x in r]):.2f}"
                  + (f" | estimate 'in library' {np.mean([x[3] for x in r]):.2f}" if name == "guess" else "") + f" | boards {np.mean([x[4] for x in r]):.1f}, from fallback {np.mean([x[5] for x in r]):.2f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("fit", "families", "check"))
    ap.add_argument("--positions", type=int, default=60)
    a = ap.parse_args()
    fit() if a.mode == "fit" else families() if a.mode == "families" else check(a.positions)

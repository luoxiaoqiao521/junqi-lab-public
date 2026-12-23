"""Tools that tell the network something, or read something out of it: the information must land on the right piece."""
import importlib.util
import types
from unittest.mock import patch

import numpy as np

from base import P3B, Player, prop, random_game, source

INFO = P3B / "info_value.py"
ROT = "c * CELLS + (c + 1) % CELLS"


@prop("rotation-table", "the square map of each seat is the judge's own rotation (an action from a square to itself does not exist)", lambda: source(INFO),
      lambda: source(INFO, (ROT, "c * CELLS + c")), rejects=(AssertionError, ValueError))
def rotation(m, rng):
    import junqi_four_dark as jf
    from junqi import judge
    assert np.array_equal(m.rotations(), np.asarray(jf.board()["rotations"])), "another map than the judge's"
    for seed in rng.integers(1 << 30, size=20):
        g, _ = random_game(int(seed), stop=int(rng.integers(150)))
        if not g.done:
            a, b = (np.asarray(judge.observe_for(g, int(g.turn), history_limit=1, canonical=c)["piece_support"]) for c in (False, True))
            assert np.array_equal(a[m.rotations()[int(g.turn)]], b), "the mover's view does not match the map"


@prop("told-kinds-fit", "telling the network a piece's kind works for every kind, up to the flag, and only narrows the candidates", lambda: source(INFO),
      lambda: source(INFO, ('np.array(obs["piece_support"], dtype=np.int64)', 'np.array(obs["piece_support"])')), rejects=(AssertionError, OverflowError))
def told(m, rng):
    from junqi import judge
    seen = []

    class Watch(Player):
        def predict(self, obs, ids, off):
            seen.append(np.asarray(obs["piece_support"]).dtype)
            return super().predict(obs, ids, off)
    games = [g for g in (random_game(int(s), stop=int(rng.integers(20, 90)))[0] for s in rng.integers(1 << 30, size=14)) if not g.done]
    told_, copies = [], [judge.replay(**judge.record(g)) for g in games]
    for g in games:                          # each seat knows one to four enemy pieces, marshals and corps commanders among them
        b, d = judge.snapshot(g)["board"], {}
        for seat in range(4):
            foes = np.flatnonzero((b[:, 0] >= 0) & (b[:, 0] % 2 != seat % 2))
            d[seat] = {int(c): (int(b[c, 0]), int(b[c, 1])) for c in np.r_[foes[b[foes, 1] >= 7][:2], rng.permutation(foes)[:2]]}
        told_.append(d)
    m.playout.checked = 0
    m.playout(Watch(int(rng.integers(1 << 30))), games, [judge.snapshot(g)["first"] for g in games], told_, [0] * len(games), verify=copies)
    assert m.playout.checked > 200 and set(seen) == {np.dtype(np.uint16)}
    for _ in range(300):
        s = rng.integers(1, 1 << 12, size=129)
        o, before, k, c = rng.integers(-1, 4, size=129), s.copy(), int(rng.integers(12)), int(rng.integers(129))
        o[c] = (int(rng.integers(4)) - 0) % 4
        s[c] |= 1 << k
        before = s.copy()
        m.tell(s, o, {c: (int(o[c]), k)}, 0)
        assert s[c] == 1 << k and not (s & ~before).any() and (s > 0).all(), "a candidate was added, or a piece lost its last one"


PERM = "perm = np.asarray(_four_dark_mirror()[0][:CELLS])"


@prop("mirror-map", "network square to board square goes through the judge's mirror, so a piece's true kind is always among its candidates",
      lambda: source(P3B / "identity_probe.py"), lambda: source(P3B / "identity_probe.py", (PERM, "perm = np.arange(CELLS)")))
def mirror_map(m, rng):
    import torch
    from base import human
    H = human("eval")
    games = [H[i] for i in rng.permutation(len(H))[:12]]
    m.DEV = "cpu"
    fake = types.SimpleNamespace(history_length=8, model=types.SimpleNamespace(_encode=lambda t: torch.zeros(len(t["cells"]), 130, 2)))
    d = m.collect(fake, games, 6, int(rng.integers(1 << 30)))
    assert len(d["k"]) > 500 and (d["s"] >> d["k"] & 1).all() and set(np.unique(d["rel"])) == {1, 2, 3}
    start = np.array([[int(h["layouts"][s][i]) for s in range(4) for i in range(25)] for h in games])
    import junqi_four_dark as jf
    slot = {(s, int(c) % 30): 25 * s + i for s, cells in enumerate(np.asarray(jf.board()["deployment_cells"]).astype(int)) for i, c in enumerate(cells)}
    from junqi import judge
    for g in range(len(games)):               # the starting square carried along belongs to a piece of that very kind
        r = d["g"] == g
        for z, k, cell, ply in zip(d["z"][r][:40], d["k"][r][:40], d["cell"][r][:40], d["ply"][r][:40]):
            h = games[g]
            x = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=-1)
            for a in h["actions"][:ply]:
                x.step(int(a))
            owner = int(judge.snapshot(x)["board"][cell, 0])
            assert int(judge.snapshot(x)["board"][cell, 1]) == k == start[g][slot[owner, int(z)]], "square, kind and start disagree"


def old_hint(oracle):
    """Until 2026-12-19: less than half of the boards say bomb -> "not a bomb"."""
    def hint(g, mover):
        from junqi import judge
        from junqi.search import information_state
        worlds = oracle._BELIEF["s"](information_state(g, 256), 16, oracle._BELIEF["rng"]).games
        boards = [judge.snapshot(w)["board"] for w in worlds]
        p = np.mean([b[:, 1] == 10 for b in boards], axis=0)
        enemy = np.isin(boards[0][:, 0], ((mover + 1) % 4, (mover + 3) % 4))
        return np.where(enemy, np.where(p >= .5, 1 << 10, 1), 0)
    oracle._belief_truth = hint
    return oracle


@prop("unsure-is-not-no", "the bomb hint says nothing about a piece the boards disagree on, and leaves room for every bomb still in play",
      lambda: source(P3B / "oracle.py"), lambda: old_hint(source(P3B / "oracle.py")))
def unsure(oracle, rng):
    from junqi import judge
    from junqi.search import sample_worlds
    drawn, silent = [], 0

    def boards(state, n, r, **k):
        drawn.append(sample_worlds(state, n, r))
        return drawn[-1]
    oracle._BELIEF.update(s=boards, rng=np.random.default_rng(int(rng.integers(1 << 30))))
    for seed in rng.integers(1 << 30, size=14):
        g, _ = random_game(int(seed), stop=int(rng.integers(20, 260)))
        if g.done:
            continue
        m = int(g.turn)
        hint = oracle._belief_truth(g, m)
        B = [judge.snapshot(w)["board"] for w in drawn[-1].games]
        p, own = np.mean([b[:, 1] == 10 for b in B], axis=0), B[0][:, 0]
        for seat in ((m + 1) % 4, (m + 3) % 4):
            c = np.flatnonzero(own == seat)
            left = max(int((b[c, 1] == 10).sum()) for b in B)
            assert (hint[c][(p[c] > .05) & (p[c] < .85)] == 0).all(), "a doubtful piece was called \"not a bomb\""
            assert (hint[c] == 1 << 10).sum() <= left and ((hint[c] != 1) & (p[c] > 0)).sum() >= min(left, (p[c] > 0).sum()), "no room for the bombs"
            silent += int((hint[c] == 0).sum())
    assert silent > 50


NOISY = '    if high < MIN_GAIN:\n        return "DROP the probing line for this network"\n'


@prop("noise-is-not-a-no", "a line of work is dropped only when the data exclude a useful gain; a noisy result stays unresolved", lambda: source(P3B / "probe_payoff.py"),
      lambda: source(P3B / "probe_payoff.py", (NOISY, NOISY.replace("high < MIN_GAIN", "True"))))
def noise(m, rng):
    control, seen = dict(diff=.3, se=.05), set()
    for _ in range(3000):
        r = dict(diff=float(rng.normal(0, .06)), se=float(rng.uniform(.002, .06)))
        v = m.verdict(control, r).split()[0].rstrip(":")
        seen.add(v)
        if v == "DROP":
            assert r["diff"] + 1.6 * r["se"] < m.MIN_GAIN, f"dropped although {r['diff']:+.3f} +- {r['se']:.3f} allows a useful gain"
        if v == "CANDIDATE":
            assert r["diff"] >= m.MIN_GAIN and r["diff"] >= 2 * r["se"]
        weak = dict(diff=float(rng.uniform(-.1, 2) * .05), se=.05)
        assert m.verdict(weak, r).startswith("NO DECISION") == (weak["diff"] < 2 * weak["se"]), "decided without a working control"
    assert seen == {"DROP", "CANDIDATE", "UNRESOLVED"}

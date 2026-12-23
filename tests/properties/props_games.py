"""Human games: replaying them, choosing training starts from them, reading clues out of them."""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np

from base import DATA, P3B, Player, human, pool, prop, random_game, source


def replay(m, games):
    """human_vs_model.py's own replay of these games against a random player, without the playouts."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "r.json"
        with patch.object(m, "CheckpointPolicy", lambda *a, **k: Player(3)), patch.object(m.human_games, "load", lambda split=None: list(games)), \
                patch.object(sys, "argv", ["x", "net", "--games", str(len(games)), "--per-class", "0", "--out", str(out)]), \
                contextlib.redirect_stdout(io.StringIO()):
            m.main()
        return json.loads(out.read_text(encoding="utf-8"))


def plain_moves(games):
    from junqi import PASS_ACTION
    return sum(int((h["actions"] < PASS_ACTION).sum()) for h in games)


def some(games, rng, n):
    return [games[i] for i in rng.permutation(len(games))[:n]]


def finished(h):
    from junqi import judge
    g = judge.game_from_layouts(h["layouts"], first=h["first"], direction=-1, allow_pass=True)
    for a in h["actions"]:
        g.step(int(a))
    return bool(g.done)


FILE = P3B / "human_vs_model.py"
RETIRE = "        if closed or any(int(x[i]) > PASS_ACTION for i in live):  # the batch judge has no resignation: copy the games\n"


@prop("record-ends-early", "a record that ends in a resignation or stops before the judge's end retires only its own slot of the batch", lambda: source(FILE),
      lambda: source(FILE, (RETIRE, "        if False:\n")), rejects=(AssertionError, ValueError, RuntimeError))
def early_end(m, rng):
    from junqi import PASS_ACTION
    every = some(human("eval"), rng, 369)
    H = [h for h in every if not finished(h)][:5] + [h for h in every if (h["actions"] > PASS_ACTION).any()][:8] + every[:4]
    assert replay(m, H)["decisions"] == plain_moves(H)


@prop("unfinished-is-not-a-draw", "a playout that is cut short is an error; it is never counted as a draw", lambda: source(FILE),
      lambda: source(FILE, ("    if (g[:, 4] == 0).any():\n", "    if False:\n")))
def unfinished(m, rng):
    from junqi import judge
    fresh = lambda: [random_game(s, stop=n)[0] for s, n in starts]
    starts = [(int(s), int(n)) for s, n in zip(rng.integers(1 << 30, size=16), rng.integers(5, 80, size=16))]
    team, games = np.array([int(g.turn) % 2 for g in fresh()]), fresh()
    score = m.playout(Player(5), games, 1, team)
    b, p = judge.batch_from_games(games), Player(5)       # the same games again, move by move, to the judge's own result
    while True:
        active, a, _ = m.decide(p, b, 1)
        if not active.size:
            break
        x = np.full(len(games), -1, np.int32)
        x[active] = a
        b.step(x, canonical=True)
    won = b.observe(history_limit=0)["global"][:, 5]
    assert np.array_equal(score, np.where(won < 0, 0, np.where(won == team, 1, -1)))
    try:
        got = m.playout(Player(5), games, 1, team, limit=int(rng.integers(2, 30)))
    except RuntimeError:
        return
    raise AssertionError(f"{int((got == 0).sum())} of {len(games)} unfinished games came back as draws")


MOVED = '[z == "1" for z in reversed(snap["moved"])]'


@prop("moved-flags", "the judge's \"moved\" text is read per square: last character first, '0' is not true", lambda: MOVED, lambda: 'snap["moved"]')
def moved_flags(code, rng):
    moved(source(FILE, (MOVED, code)), rng)


@prop("moved-flags-order", "the judge's \"moved\" text is not read from the front (found while writing this test, 2026-12-22)", lambda: MOVED,
      lambda: '[z == "1" for z in str(snap["moved"])]')
def moved_order(code, rng):
    from base import ROOT
    moved(source(FILE, (MOVED, code)), rng)
    for f in sorted((ROOT / "tests/p3b").glob("*.py")):     # every live reader of the text turns it round
        for line in f.read_text(encoding="utf-8").splitlines():
            if ')["moved"]' in line or 'snap["moved"]' in line:
                assert "[::-1]" in line or "reversed(" in line, f"{f.name} reads the moved text from the front: {line.strip()[:80]}"


def moved(m, rng):
    from junqi import CELLS, PASS_ACTION, judge
    H, low, high = some(human("eval"), rng, 10), 0, 0
    for h in H:   # independent count: an engineer may take a back-row piece that never moved; low leaves out possible recaptures
        g = judge.game_from_layouts(h["layouts"], first=h["first"], direction=-1, allow_pass=True)
        still, fight = np.ones(CELLS, bool), {}
        for ply, a in enumerate(h["actions"]):
            a, b = int(a), judge.snapshot(g)["board"]
            assert [z == "1" for z in reversed(judge.snapshot(g)["moved"])] == [bool(o >= 0 and not s) for o, s in zip(b[:, 0], still)], "moved flags"
            if a < PASS_ACTION:
                to = [int(z) % CELLS for z in g.legal_actions(canonical=False) if z < PASS_ACTION and b[z // CELLS, 1] == 0]
                hits = [d for d in to if b[d, 0] >= 0 and d < 120 and d % 30 // 5 >= 4 and still[d]]
                high += bool(hits)
                low += any(ply - fight.get(d, -99) > 4 for d in hits)
            g.step(a)
            if a < PASS_ACTION:
                s, d = divmod(a, CELLS)
                n = judge.snapshot(g)["board"]
                if b[d, 0] >= 0:
                    fight[d] = ply
                if n[d, 0] == b[s, 0] and n[d, 1] == b[s, 1]:
                    still[d] = False
                elif n[d, 0] < 0:
                    still[d] = True
                still[s] = True
            n = judge.snapshot(g)["board"]
            still[n[:, 0] < 0] = True
    got = replay(m, H)["rates"]["engineer_back"]["chances"]
    assert 0 < low <= got <= high, f"{got} chances, expected {low} to {high}"


@prop("rail-contact", "who can hit whom next move follows road and rail: every legal attack over one step joins two neighbours", lambda: source(P3B / "clues.py"),
      lambda: source(P3B / "clues.py", ('if name.endswith("_edges"):', 'if name == "road_edges":')))
def rail_contact(m, rng):
    from junqi import CELLS, PASS_ACTION, judge
    adj, _, camp = m.geometry()
    seen = 0
    for seed in rng.integers(1 << 30, size=40):
        g, _ = random_game(int(seed), stop=int(rng.integers(10, 200)))
        if g.done:
            continue
        b, legal = judge.snapshot(g)["board"], {int(a) for a in g.legal_actions(canonical=False) if a < PASS_ACTION}
        full = {int(d) for d in np.flatnonzero(b[:, 0] >= 0)}
        mine = [int(c) for c in np.flatnonzero(b[:, 0] == int(g.turn)) if b[c, 1] not in (9, 11) and not (c < 120 and c % 30 // 5 == 5 and c % 5 in (1, 3))]
        for c in mine:
            for d in adj[c]:      # a neighbour that is empty, or an enemy outside a camp, can be entered now
                if d not in full or (b[d, 0] % 2 != b[c, 0] % 2 and not camp[d]):
                    assert c * CELLS + d in legal, f"{c} and {d} are no neighbours"
            shut = {d for d in range(CELLS) if c * CELLS + d in legal} - set(adj[c])
            for d in shut:        # everything farther away needs an open neighbour on the way
                assert any(x not in full for x in adj[c]), f"{c} reaches {d} without passing a neighbour: contact is missing"
            seen += len(adj[c])
        near = sum(d in adj[c] for c in mine for d in range(CELLS) if c * CELLS + d in legal)
        assert near >= sum(c * CELLS + d in legal for c in mine for d in judge_neighbours()[c]), "legal one-step moves between squares that are not neighbours"
    assert seen > 500


def judge_neighbours():
    import junqi_four_dark as jf
    m = jf.board_adjacency()
    return [np.flatnonzero(m[c]) for c in range(len(m))]


def mirrored(layouts):
    """Each layout as it looks when a counterclockwise game is mirrored to clockwise play."""
    from junqi.agent import mirror_four_dark_openings
    x = np.asarray(layouts, np.uint8).reshape(-1, 25)
    four = np.repeat(x[:, None], 4, axis=1)
    m, _, _ = mirror_four_dark_openings(four.copy(), np.zeros(len(x), np.uint8), np.full((len(x), 1), -1, np.int32))
    return np.asarray(m)[:, 0]


def ids(layouts):
    return {bytes(x) for x in np.asarray(layouts, np.uint8).reshape(-1, 25)}


OPENINGS = P3B / "openings.py"


def build(m, games, *options):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "o.npz"
        with patch.object(m, "OUT", DATA / "human-dj/openings.npz"), patch.object(m.human_games, "load", lambda split=None: list(games)), \
                patch.object(sys, "argv", ["x", *options, "--out", str(out)]), contextlib.redirect_stdout(io.StringIO()):
            m.main()
        return dict(np.load(out))


@prop("no-test-layout-in-starts", "no layout of the test pool is in the training starts, neither as recorded nor as mirrored for training", lambda: source(OPENINGS),
      lambda: source(OPENINGS, ("np.concatenate([four[0], np.asarray(mirrored)[0]])", "four[0]")))
def no_test_layout(m, rng):
    test, H = ids(pool("human-eval.json")), human("train")
    hit = ids(mirrored(np.concatenate([h["layouts"] for h in H]))[np.array([bytes(x) in test for x in mirrored(np.concatenate([h["layouts"] for h in H]))])])
    leaky = [h for h in H if ids(mirrored(h["layouts"])) & hit and not ids(h["layouts"]) & test]
    z = build(m, some(leaky, rng, 6) + some([h for h in H if not ids(mirrored(h["layouts"])) & test], rng, 6), "visible")
    assert len(z["layouts"]) and not (ids(z["layouts"]) | ids(mirrored(z["layouts"]))) & test, "a test layout is in the starts"
    real = dict(np.load(DATA / "human-dj/openings-visible.npz"))["layouts"]
    assert not (ids(real) | ids(mirrored(real))) & test, "openings-visible.npz holds a test layout"
    train, clean = pool("human-train.json"), pool("human-eval-clean.json")
    assert not (ids(train) | ids(mirrored(train))) & ids(clean), "human-train.json holds a layout of the clean test pool"


def by_outcome(h, clean):
    """Generation 2: starts 3 to 10 own moves before a flag was taken, so the future chose them."""
    m, out = source(OPENINGS), set()
    for ply, s in m.captures(h):
        own = np.flatnonzero(h["seats"][:ply + 1] == s)
        out.update(int(x) for x in own[-11:-3])
    return sorted(x for x in out if x < clean)


@prop("start-not-from-the-future", "whether a position is a training start depends only on what happened before it", lambda: source(OPENINGS).assaults, lambda: by_outcome)
def causal_start(choose, rng):
    found = 0
    for h in some([h for h in human("train") if h["winner"] >= 0], rng, 25):
        n = int(np.argmax(np.r_[h["actions"], 16641] >= 16641))
        if n < 20:
            continue
        points = choose(h, n)
        for t in some(points, rng, 3) + rng.integers(1, n, size=2).tolist():
            cut = dict(h, actions=h["actions"][:t + 1], seats=h["seats"][:t + 1])
            assert (t in choose(cut, t + 1)) == (t in points), f"ply {t} is chosen only when the rest of the game is known"
        found += len(points)
    assert found > 20


@prop("no-test-game-in-library", "the guesser scored on held-out human games knows only layouts of the training games", lambda: "factory_human_games", lambda: "factory")
def fair_library(factory, rng):
    import human_games
    m = source(P3B / "guess_sampler.py")
    m.LAYOUTS = DATA / "layouts-dj"
    m.GuessSampler = lambda library=None, **k: m.pool("human-train.json") if library is None else library    # the library, without the network
    with patch.object(human_games, "load", human):
        lib = ids(getattr(m, factory)())
    train, held = (ids(mirrored(np.concatenate([h["layouts"] for h in human(s)]))) for s in ("train", "eval"))
    assert np.mean([x in lib for x in held]) <= np.mean([x in train for x in held]), f"{np.mean([x in lib for x in held]):.0%} of the held-out layouts are in the library"
    assert lib <= train, f"{len(lib - train)} layouts of the library come from no training game"

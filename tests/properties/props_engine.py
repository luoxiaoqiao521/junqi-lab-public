"""Rules of the judge, and the two referees in step."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

from base import MAIN, P3B, ROOT, SEARCH, need, prop, random_game, source

CAMP, HQ = 1, 2


def neighbours():
    import junqi_four_dark as jf
    b = jf.board()
    near = [set() for _ in range(129)]
    for x, y in np.concatenate([b["road_edges"], b["rail_edges"]]):
        near[x].add(int(y))
        near[y].add(int(x))
    return near, np.asarray(b["terrain"])


def can_leave(board, seat, near, terrain):
    """The platform's rule (docs/four-dark-rules.md of DeepJunqi): some movable piece stands beside a camp, an empty point or an enemy."""
    for c in np.flatnonzero(board[:, 0] == seat):
        if board[c, 1] in (9, 11) or terrain[c] == HQ:
            continue
        if any(terrain[d] == CAMP or board[d, 0] < 0 or board[d, 0] % 2 != seat % 2 for d in near[c]):
            return True
    return False


def has_piece(board, seat, near, terrain):
    """Until 2026-12-05: any movable piece outside a headquarters was enough, even walled in by its own mines."""
    return any(board[c, 1] not in (9, 11) and terrain[c] != HQ for c in np.flatnonzero(board[:, 0] == seat))


@prop("walled-in-seat", "a seat whose pieces are all walled in, by its own mines too, leaves the game at once", lambda: can_leave, lambda: has_piece)
def walled_in(rule, rng):
    from junqi import CELLS, PASS_ACTION, judge
    near, terrain = neighbours()
    out = 0
    for seed in rng.integers(1 << 30, size=60):
        line = random_game(int(seed))[1]
        g = judge.game_from_layouts(judge.random_layouts(int(seed)), first=int(seed) % 4, direction=1, allow_pass=True)
        for a in line:
            s = judge.snapshot(g)
            g.step(a)
            if a >= PASS_ACTION:
                continue
            t, (x, y) = judge.snapshot(g), divmod(a, CELLS)
            if "FLAG_CAPTURED" in [q for p, q in zip(s["elimination_reasons"], t["elimination_reasons"]) if p != q]:
                continue
            b, seats = s["board"].copy(), [int(s["board"][y, 0]), int(s["turn"])]     # the attacked seat is judged first, then the mover
            r = int(g.observe(history_limit=1)["history"][-1][3])                      # 0 moved, 1 attacker won, 2 defender won, 3 both gone
            b[y] = b[x] if r < 2 else b[y] if r == 2 else (-1, -1)
            b[x] = (-1, -1)
            for seat in seats:
                if seat < 0:
                    continue
                gone = t["elimination_reasons"][seat] == "NO_LEGAL_MOVE"
                assert gone == (not rule(b, seat, near, terrain)), f"seat {seat} ply {t['ply']} seed {seed}: the judge says {'out' if gone else 'in'}"
                out += gone
                b[b[:, 0] == seat] = (-1, -1) if gone else b[b[:, 0] == seat]
                if gone and not t["alive"][(seat + 2) % 4]:
                    break                                                              # the game is decided
    assert out > 20, "too few exits to say anything"


def lockstep(rules):
    exe = MAIN / "build/fw1/d08a.exe"
    need(exe, MAIN / "data/derived/hv3/b3-1.bin", MAIN / "build/b7/runs/mixadj/net.bin", MAIN / "build/quarantine/deepjunqi/build")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    r = subprocess.run([sys.executable, str(ROOT / "tests/p0b/bridge.py"), "lockstep", str(exe), "3", "0", "90000"], cwd=str(MAIN), capture_output=True, text=True,
                       env=dict(env, JUNQI_RULE_FILE=str(ROOT / "config" / rules)), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    rows = [json.loads(x) for x in r.stdout.splitlines() if x.startswith("{")]
    if len(rows) != 4:
        raise RuntimeError(r.stderr[-300:])
    return rows


@prop("stuck-seat-both-engines", "our engine and DeepJunqi's judge drop a seat without a legal move on the same ply", lambda: "ruleset-selfplay-cw-v3.json",
      lambda: "ruleset-selfplay-cw-v2.json")
def stuck_seat(rules, rng):
    rows = lockstep(rules)
    assert rows[-1]["with_differences"] == 0, [r["diffs"] for r in rows if r.get("diffs")]


OLD_LEGS = [("        first=first,\n", "        first=(first + leg) % SEATS,\n"), ("        layouts=layouts,\n", "        layouts=np.roll(layouts, leg, axis=0),\n")]


@prop("paired-same-opening", "both games of a pair start from the same layouts and the same first seat, only the players swap",
      lambda: source(SEARCH / "src/junqi/search.py", package="junqi"), lambda: source(SEARCH / "src/junqi/search.py", *OLD_LEGS, package="junqi"))
def paired(search, rng):
    from unittest.mock import patch
    legs = []

    def play(a, b, *, layouts, first, **options):
        legs.append((a, layouts.copy(), first))
        return int(rng.integers(-1, 2)), {"actions": []}

    class One:
        def summary(self):
            return {}
    one, two = One(), One()
    with patch("junqi.arena.play_game", play):
        search.evaluate_search(one, two, pairs=8, seed=int(rng.integers(1 << 30)))
    for x, y in zip(legs[::2], legs[1::2]):
        assert x[0] is one and y[0] is two
        assert x[2] == y[2] and np.array_equal(x[1], y[1]), "the second game starts from another position"


OLD_COUNT = [('    global_features[:, 10] = np.minimum(global_features[:, 10], length)\n', "")]


@prop("short-history-window", "a network with a shorter memory sees exactly what the judge shows for that length",
      lambda: source(SEARCH / "src/junqi/agent.py", package="junqi"), lambda: source(SEARCH / "src/junqi/agent.py", *OLD_COUNT, package="junqi"))
def short_history(agent, rng):
    for seed in rng.integers(1 << 30, size=20):
        g, line = random_game(int(seed), stop=int(rng.integers(3, 120)))
        for have, want in ((64, 16), (16, 64), (32, 32)):
            x = agent.fit_history({k: np.asarray(v)[None] for k, v in g.observe(history_limit=have, canonical=True).items()}, want)
            y = g.observe(history_limit=min(have, want), canonical=True)
            for k in ("global", "cells", "piece_support"):
                assert np.array_equal(x[k][0], y[k]), f"{k} differs at ply {len(line)} for {have} -> {want}"
            assert x["history"].shape[1] == want and np.array_equal(x["history"][0][-min(have, want):], y["history"]), "history differs"


OLD_VALUE = [("_outcome_value(value, 0.0)", "np.asarray(value)[:, 1]")]


@prop("value-is-win-minus-loss", "a cut rollout is worth P(win) - P(loss) for the planning seat's team; the network returns three logits, not a value",
      lambda: source(P3B / "plan_search.py"), lambda: source(P3B / "plan_search.py", *OLD_VALUE))
def leaf_value(plan, rng):
    from junqi import judge
    from base import Player

    class Sure(Player):
        def value(self, obs, n):
            self.seen = np.tile(np.float32(self.logits), (n, 1))
            return self.seen
    for _ in range(12):
        games = [random_game(int(s), stop=int(rng.integers(5, 60)))[0] for s in rng.integers(1 << 30, size=8)]
        games = [g for g in games if not g.done]
        p = Sure(int(rng.integers(1 << 30)))
        p.logits = rng.normal(size=3) * 3
        q = np.exp(p.logits - p.logits.max())
        want = (q[2] - q[0]) / q.sum()
        first, depth = np.array([judge.snapshot(g)["first"] for g in games]), int(rng.integers(1, 8))
        turns = np.array([(judge.snapshot(g)["turn"] + depth - 1) % 2 for g in games])   # the team to move at the cut, if no seat has left
        whole = np.array([all(judge.snapshot(g)["alive"]) for g in games])
        for seat in (0, 1):
            got, _, _ = plan.simulate(p, [judge.replay(**judge.record(g)) for g in games], np.full(len(games), seat), first, 1, depth)
            sign = np.where(turns == seat, 1, -1)
            ok = np.isclose(got, want * sign) | ~whole | (np.abs(got) == 1)
            assert ok.all() and (np.abs(got) <= 1).all(), f"leaf {got[~ok][:3]}, expected +-{want:.3f}"

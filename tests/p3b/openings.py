"""Tactical openings (TACTICS-openings): start library for move_train --replay-start-library, cut a few moves before
human flag captures. No tactic is labelled or rewarded: games simply begin there and are played to the real end.

usage: openings.py visible [--per-game 4]      starts chosen only by what has already happened (use this one)
       openings.py build [--near 3] [--far 10]     (PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build)
"visible": positions where a team has fought in a living enemy's home area within the last 12 plies, whatever happened
later. "build": one row per flag capture; it selects on the future (the attacked headquarters always holds the flag), so
training from it teaches blind optimism; kept only to reproduce generation 2.
"build" uses one row per flag capture in the training split of the human games (held-out games are never used): the start is drawn
between the captor's <far>-th and <near>-th last own move before the capture, always with the captor to move or just
before. Games holding any layout of human-eval.json, as recorded or as mirrored for training, are dropped (before
2026-12-22 09:20Z only whole games were compared, and 431 of 1,117 test layouts leaked in). Rows keep only plain moves (no passes or resignations) before the cut. Writes data/derived/human-dj/openings.npz.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from junqi import CELLS, PASS_ACTION, SEATS, judge, transform_action
from junqi.agent import mirror_four_dark_openings

sys.path.insert(0, str(Path(__file__).resolve().parent))
import human_games  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "data/derived/human-dj/openings.npz"


def assaults(h, clean):
    """Plies t (before move t) at which some team has fought in a living enemy's home area within the last 12 plies.
    Uses only events before t, never the outcome."""
    g = judge.game_from_layouts(h["layouts"], first=h["first"], direction=-1, allow_pass=True)
    b = judge.snapshot(g)["board"].copy()
    home = b[:, 0].copy()
    last, out = {}, []
    for ply in range(clean):
        s = judge.snapshot(g)
        if ply >= 8 and any(ply - t <= 12 and s["alive"][x] for x, t in last.items()):
            out.append(ply)
        a = int(h["actions"][ply])
        m, d = int(g.turn), a % CELLS
        x = int(home[d])
        if s["board"][d, 0] >= 0 and x >= 0 and x == s["board"][d, 0] and x % 2 != m % 2:
            last[x] = ply
        g.step(a)
        if g.done:
            break
    return out


def captures(h):
    """(ply, captor seat) of every enemy flag taken."""
    g = judge.game_from_layouts(h["layouts"], first=h["first"], direction=-1, allow_pass=True)
    kind = judge.snapshot(g)["board"].copy()
    flags = {int(c): int(kind[c, 0]) for c in np.flatnonzero(kind[:, 1] == 11)}  # flags never move
    out = []
    dead = set()
    for ply, (a, s) in enumerate(zip(h["actions"], h["seats"])):
        a, s = int(a), int(s)
        d = a % CELLS
        if a < PASS_ACTION and d in flags and flags[d] not in dead and flags[d] % 2 != s % 2:
            out.append((ply, s))
        g.step(a)
        st = judge.snapshot(g)["alive"]
        dead = {x for x in range(SEATS) if not st[x]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("build", "visible"))
    ap.add_argument("--per-game", type=int, default=4)
    ap.add_argument("--near", type=int, default=3)
    ap.add_argument("--far", type=int, default=10)
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    stats, rows, rng = Counter(), [], np.random.default_rng(20261222)
    test = {tuple(x) for x in json.load(open(OUT.parents[1] / "layouts-dj/human-eval.json"))["layouts"]}
    for h in human_games.load("train"):
        stats["games"] += 1
        four = np.asarray(h["layouts"], np.uint8)[None]
        mirrored, _, _ = mirror_four_dark_openings(four.copy(), np.array([h["first"]], np.uint8), np.full((1, 1), -1, np.int32))
        if any(tuple(map(int, x)) in test for x in np.concatenate([four[0], np.asarray(mirrored)[0]])):
            stats["holds a test layout"] += 1
            continue
        odd = np.flatnonzero(h["actions"] >= PASS_ACTION)
        clean = int(odd[0]) if len(odd) else len(h["actions"])
        if a.mode == "visible":
            can = [transform_action(int(x), -int(q) % SEATS) for x, q in zip(h["actions"][:clean], h["seats"][:clean])]
            points = assaults(h, clean)
            stats["positions available"] += len(points)
            taken = []
            for t in rng.permutation(points):
                if len(taken) < a.per_game and all(abs(t - u) >= 12 for u in taken):
                    taken.append(int(t))
                    rows.append((h["layouts"], h["first"], h["actions"][:t + 1], can[:t + 1], int(t), int(t) + 1))
            stats["kept"] += len(taken)
            continue
        for ply, s in captures(h):
            stats["captures"] += 1
            own = np.flatnonzero(h["seats"][: ply + 1] == s)  # own[-1] is the capture itself
            if len(own) <= a.near + 1:
                stats["too early"] += 1
                continue
            lo, hi = int(own[max(0, len(own) - 1 - a.far)]), int(own[len(own) - 1 - a.near]) + 1
            hi = min(hi, clean)
            if hi <= lo or lo < 8:
                stats["pass or resignation before the cut"] += 1
                continue
            pre = h["actions"][:hi]
            can = [transform_action(int(x), -int(q) % SEATS) for x, q in zip(pre, h["seats"][:hi])]
            rows.append((h["layouts"], h["first"], pre, can, lo, hi))
            stats["kept"] += 1
    width = max(r[5] for r in rows)
    pad = lambda k: np.stack([np.r_[np.asarray(r[k], np.int32), np.full(width - r[5], -1, np.int32)] for r in rows])
    lo, hi = np.array([r[4] for r in rows]), np.array([r[5] for r in rows], np.int32)
    np.savez_compressed(a.out, layouts=np.stack([r[0] for r in rows]), first=np.array([r[1] for r in rows], np.uint8),
                        direction=np.full(len(rows), -1, np.int8), limit=hi, start=lo.astype(np.int32),
                        window=np.array([lo.min(), width], np.int32), prefix=pad(2), canonical=pad(3))
    print(dict(stats), "start ply quartiles", np.percentile(lo, [25, 50, 75]).astype(int).tolist(), "start points", int((hi - lo).sum()))


if __name__ == "__main__":
    main()

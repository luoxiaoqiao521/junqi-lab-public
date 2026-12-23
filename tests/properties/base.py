"""Shared parts of the property tests: one registered property per bug we have fixed (see README.md).

A property is a function check(subject, rng) that raises AssertionError when the rule is broken. `good()` returns the code as it is now,
`broken()` the same code with the fix taken out, usually by source(): the current file with a few lines put back to what they were.
run.py --prove demands that check accepts good() and rejects broken(); if the fixed lines are gone from the file, that is an error too
(Stale), so a test cannot quietly stop testing anything.
"""
import json
import os
import sys
import types
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MAIN = Path(os.environ.get("JUNQI_MAIN", "D:/junqi-lab"))  # data, weights and builds are not in git
DATA = (ROOT if (ROOT / "data/derived/human-dj").is_dir() else MAIN) / "data/derived"
P3B, TOOLS = ROOT / "tests/p3b", ROOT / "tools"
TRAINER = Path(os.environ.get("JUNQI_DJ_TRAIN", "D:/junqi-dj"))  # the checkout whose move_train.py runs
SEARCH = Path(os.environ.get("JUNQI_DJ", "D:/junqi-dj"))
PROPS = {}


class Stale(Exception):
    """The lines a broken variant takes out are no longer in the file: rewrite the test."""


class Skip(Exception):
    """A file this test needs is not on this machine."""


def prop(pid, title, good, broken, rejects=(AssertionError,)):
    """rejects: what the old code raises or makes check raise. Keep it narrow: a typo in a test must not count as a proof."""
    def register(check):
        assert pid not in PROPS, pid
        PROPS[pid] = dict(id=pid, title=title, good=good, broken=broken, rejects=rejects, check=check)
        return check
    return register


def rng(pid, seed=0):
    return np.random.default_rng([zlib.crc32(pid.encode()), seed])


def source(path, *swaps, package=""):
    """A module made from the file, with (fixed text, old text) replaced. No swaps: the file as it is."""
    text = Path(path).read_text(encoding="utf-8")
    for new, old in swaps:
        if new not in text:
            raise Stale(f"{Path(path).name}: {new.strip()[:80]!r}")
        text = text.replace(new, old)
    source.count = getattr(source, "count", 0) + 1
    name = (package + "." if package else "") + f"prop{source.count}_{Path(path).stem}"
    m = types.ModuleType(name)
    m.__file__, m.__package__ = str(path), package
    sys.modules[name] = m
    exec(compile(text, str(path), "exec"), m.__dict__)
    return m


def need(*paths):
    for p in paths:
        if not Path(p).exists():
            raise Skip(f"missing {p}")


def pool(name):
    need(DATA / "layouts-dj" / name)
    return np.asarray(json.loads((DATA / "layouts-dj" / name).read_text(encoding="utf-8"))["layouts"], np.uint8)


def human(split=None):
    """human_games.load with every array read once (the original reads the archive again for each game)."""
    f = DATA / "human-dj/games.npz"
    need(f)
    if not hasattr(human, "all"):
        z = dict(np.load(f))
        ends = np.cumsum(z["lengths"])
        human.all = [dict(layouts=z["layouts"][i], first=int(z["first"][i]), actions=z["actions"][e - n:e], seats=z["seats"][e - n:e],
                          winner=int(z["winner"][i]), held_out=bool(z["held_out"][i])) for i, (e, n) in enumerate(zip(ends, z["lengths"]))]
    return [h for h in human.all if split is None or h["held_out"] == (split == "eval")]


class Player:
    """Plays random legal moves; stands in for the network so that every test runs on the CPU in seconds."""
    history_length = 8

    def __init__(self, seed=0):
        self.rng = np.random.default_rng(seed)

    def predict(self, obs, ids, off):
        from junqi.agent import pad_legal
        x = pad_legal(ids, off)
        score = np.where(x >= 0, self.rng.random(x.shape), -np.inf)
        return None, np.where(x >= 129 * 129, score - 2, score), self.value(obs, len(x))  # passes only when nothing else is legal

    def value(self, obs, n):
        return self.rng.normal(size=(n, 3)).astype(np.float32)


def random_game(seed, direction=1, stop=None, **options):
    """(game, absolute actions) of random plain moves up to `stop` plies or the end."""
    from junqi import PASS_ACTION, judge
    options = dict(dict(allow_pass=True), **options)
    r = np.random.default_rng([seed, 77])
    g = judge.game_from_layouts(judge.random_layouts(int(seed)), first=int(seed) % 4, direction=direction, **options)
    line = []
    while not g.done and (stop is None or len(line) < stop):
        a = np.asarray(g.legal_actions())
        plain = a[a < PASS_ACTION]
        a = plain if len(plain) else a
        line.append(int(a[r.integers(len(a))]))
        g.step(line[-1])
    return g, line

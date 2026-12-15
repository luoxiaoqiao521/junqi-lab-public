"""Local split only. Neither raw identifiers nor their digests leave this process."""
from collections import Counter, defaultdict
from hashlib import sha256
import os
from random import Random

from audit_qq_archive import SEAT_BLOCKS
from chain_h_formats import qq_game
from intake import MODES, c3, hashes, require, sources

SEED = 20261213
TARGETS = {"pilot": (100, 100), "test": (250, 60), "calibration": (75, 20)}


def index_ids():
    # Group conservatively on either nonempty NUL-terminated name or nonzero
    # four-byte account field. These are opaque proxies, not verified identities.
    salt = os.urandom(32)
    ids = defaultdict(set)
    for source in sources.sources(Counter()):
        raw = source.raw
        if not raw.startswith(b"QQGame JQS"):
            continue
        try:
            record = qq_game(raw)
        except (ValueError, KeyError):
            continue
        path = hashes(record.board, record.moves)[1]
        for block in SEAT_BLOCKS:
            name = raw[block-20:block].partition(b"\0")[0]
            account = raw[block+32:block+36]
            if name:
                ids[path].add(("name", sha256(salt+name).digest()))
            if account != bytes(4):
                ids[path].add(("account", sha256(salt+account).digest()))
    return ids


def links(native, games):
    names = index_ids()
    by_key = defaultdict(set)
    coverage = Counter()
    for i, game in enumerate(games):
        r = qq_game(game.tape)
        family, path = hashes(r.board, r.moves)
        _, layouts = native.inspect_tape(game.tape)
        table = c3.family_key(layouts, native.mirror)
        require(path not in by_key, "duplicate game")
        coverage.update(set(kind for kind, _ in names[path]))
        for key in (path, family, table, *names[path]):
            by_key[key].add(i)
    graph = [set() for _ in games]
    for members in by_key.values():
        for i in members:
            graph[i].update(members)
    return graph, dict(coverage)


def reserve(pool, graph, modes, sizes, order):
    # Keep linked games together where possible. Purge the remaining boundary.
    fold, boundary = set(), set()
    for mode, n in zip(MODES, sizes, strict=True):
        candidates = {i for i in pool if modes[i] == mode}
        require(len(candidates) >= n, "held-out capacity")
        for _ in range(n):
            def cost(i):
                return (len((graph[i] & pool) - boundary), i not in boundary, order[i])
            chosen = min(candidates, key=cost)
            candidates.remove(chosen)
            fold.add(chosen)
            boundary.update(graph[chosen])
    pool.difference_update(boundary)
    return fold


def split(native, games):
    graph, coverage = links(native, games)
    modes = [g.mode for g in games]
    pool = set(range(len(games)))
    rng = Random(SEED)
    order = [rng.random() for _ in games]
    parts = {key: reserve(pool, graph, modes, counts, order) for key, counts in TARGETS.items()}
    parts["train"] = pool
    used = set()
    panel = {}
    for key, group in parts.items():
        require(not any(graph[i] & used for i in group), "player or layout leakage")
        used.update(group)
        panel[key] = [games[i] for i in sorted(group, key=order.__getitem__)]
        require(set(g.mode for g in panel[key]) == set(MODES), "missing mode")
    counts = {k: dict(Counter(g.mode for g in rows)) for k, rows in panel.items()}
    purged = Counter(m for i, m in enumerate(modes) if i not in used)
    return panel, dict(folds=counts, purged=dict(purged), proxy_coverage=coverage, seed=SEED)

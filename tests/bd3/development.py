"""Rebuild BD2's held-out pilot. No raw token, tape or per-game key is saved."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json

import lightgbm
import numpy as np
import scipy

import bridge
from bridge import ROOT, PROOF
from fit import OUT as BD2, WORKERS, batch_logits, chunks, limit, load, normalize, selected
from intake import MODES, census, digest, require
from panel import links, split

OUT = ROOT / "data/derived/bd3"
BOMB = 2  # core/types.h


def frozen():
    path = BD2 / "full-frozen.json"
    require(digest(path) == (BD2 / "test.opened").read_text(), "BD2 seal")
    meta = json.loads(path.read_bytes())
    files = sorted(p for p in (ROOT / "tests/bd2").iterdir() if p.suffix in (".cpp", ".h", ".py"))
    # The original working files used LF and the new checkout uses CRLF.
    source = "".join(sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in files)
    require(sha256(source.encode()).hexdigest() == meta["source"], "BD2 code")
    require(digest(BD2 / "library.json") == meta["library_prior"], "BD2 prior")
    require(digest(PROOF) == meta["proof_sha256"], "proof settings")
    require(meta["dependencies"] == dict(lightgbm=lightgbm.__version__, numpy=np.__version__,
                                         scipy=scipy.__version__), "training dependencies")
    return meta


def halves(graph, modes):
    """Subset sum on linked components, breaking ties by BD2's seeded order."""
    target = tuple(modes.count(m)//2 for m in MODES)
    require(2*sum(target) == len(modes), "uneven mode counts")
    seen, possible = set(), {(0, 0): set()}
    for i in range(len(modes)):
        if i in seen:
            continue
        group, todo = set(), {i}
        while todo:
            j = todo.pop()
            group.add(j)
            todo.update(graph[j]-group)
        seen.update(group)
        a, b = (sum(modes[j] == m for j in group) for m in MODES)
        for (x, y), chosen in list(possible.items()):
            key = x+a, y+b
            if key[0] <= target[0] and key[1] <= target[1] and key not in possible:
                possible[key] = chosen | group
        if target in possible:
            break
    require(target in possible, "cannot halve by component")
    train = possible[target]
    test = set(range(len(modes)))-train
    require(not any(graph[i] & test for i in train), "linked development halves")
    return [sorted(train), sorted(test)]


def setup(test=False, native=None):
    meta = frozen()
    bridge.OUT = OUT  # Redirect only compiler scratch. fit.load still reads the BD2 weights.
    if native is None:
        native = bridge.Bridge(bridge.build())
    hashes = native.fingerprints()
    require(all(hashes[k] == v for k, v in meta["hashes"].items() if k != "bd2.dll"), "profiles")
    games, priors, weights, info = census(native)
    panel, counts = split(native, games)
    require(counts == meta["panel"] and info == meta["census"], "census or folds")
    require(json.loads(json.dumps(priors[-1])) == json.loads((BD2 / "library.json").read_bytes()), "prior")
    native.setup(priors, weights)
    if test:
        return native, load("full", meta["fit"]), meta["calibration"]["temperatures"], panel["test"], hashes
    dev = panel["pilot"]
    graph, _ = links(native, dev)
    halves_idx = halves(graph, [g.mode for g in dev])
    sample = [[dev[i] for i in indices] for indices in halves_idx]
    return native, load("full", meta["fit"]), meta["calibration"]["temperatures"], sample, hashes


def batches(native, models, temperatures, games, start, engine=False):
    extract = (lambda seed: native.extract(seed=seed)) if engine else native.extract
    with ThreadPoolExecutor(WORKERS) as pool:
        for group in chunks(games, 12):
            limit(start)
            data = list(pool.map(extract, group))
            try:
                for batch, z in zip(data, batch_logits(data, models), strict=True):
                    p = [normalize(a, t) for a, t in zip(z, temperatures, strict=True)]
                    batch.project(p, 0)
                    yield batch, p
            finally:
                for batch in data:
                    batch.close()


def counts(native, models, temperatures, sample, start):
    result = {}
    for name, games in zip(("fit", "validation"), sample, strict=True):
        groups = {m: Counter(games=0, events=0, contributing=0) for m in MODES}
        for batch, p in batches(native, models, temperatures, games, start):
            n = int((p[1][selected(batch.rows[1], 1), BOMB] > .7).sum()) if len(p[1]) else 0
            groups[batch.mode].update(games=1, events=n, contributing=int(n > 0))
        result[name] = groups
    return result

"""Export the local human game records to DeepJunqi judge records, without any player information.

usage (repo root):
  build/venv-rocm/Scripts/python.exe -I -B -X utf8 tests/p3b/human_games.py export
Walks the same archive as tests/hg1 (read only), decodes each unique JGS file with DeepJunqi's reader and keeps only
games its judge replays exactly (every collision, exit and result). Writes data/derived/human-dj/games.npz (git-ignored):
layouts, first seat, actions (absolute ids, counterclockwise as recorded), the acting seat of each ply and the winner.
Player names, accounts, file names and paths are dropped at decoding and never printed. The split is by a hash of the
four layouts: 1 in 10 games is held out ("eval") and must not be used for training.
"""
import hashlib
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/derived/human-dj/games.npz"


def export():
    sys.path[:0] = [str(ROOT / "tests/hg1"), str(ROOT / "tools"), str(ROOT / "tests"), "D:/junqi-dj", "D:/junqi-dj/src",
                    "D:/junqi-dj/build"]
    import run as hg1
    from utils.import_replays import decode_jgs, verify_replay
    seen, stats = set(), Counter()
    L, F, A, S, N, W, E = [], [], [], [], [], [], []
    for src in hg1.records(Counter()):
        if src.extension != ".jgs" or not src.raw:
            continue
        d = hashlib.sha256(src.raw).digest()
        if d in seen:
            continue
        seen.add(d)
        try:
            r = decode_jgs(src.raw)
            seats = []
            g = verify_replay(r, actors=seats)
        except ValueError as e:
            stats["rejected: " + str(e).split(":")[-1].strip()[:40]] += 1
            continue
        key = hashlib.sha256(np.asarray(r.record["layouts"], np.uint8).tobytes() + np.asarray(r.record["actions"], np.int32).tobytes()).digest()
        if key in seen:
            stats["duplicate game"] += 1
            continue
        seen.add(key)
        L.append(r.record["layouts"]); F.append(r.record["first"]); A += list(r.record["actions"]); S += seats
        N.append(len(seats)); W.append(int(g.winner) if g.done else -2)
        E.append(hashlib.sha256(np.asarray(r.record["layouts"], np.uint8).tobytes()).digest()[0] % 10 == 0)
        stats["kept"] += 1
    np.savez_compressed(OUT, layouts=np.asarray(L, np.uint8), first=np.asarray(F, np.int8), actions=np.asarray(A, np.int32),
                        seats=np.asarray(S, np.int8), lengths=np.asarray(N, np.int32), winner=np.asarray(W, np.int8),
                        held_out=np.asarray(E, bool))
    print(dict(stats.most_common(12)), "plies", len(A), "held out", int(np.sum(E)))


def load(split=None):
    """List of dicts: layouts, first, actions, seats, winner (-1 draw, -2 not finished by the judge), held_out."""
    z = dict(np.load(OUT))  # every array once: an open archive unpacks the whole array again at each access
    ends = np.cumsum(z["lengths"])
    out = []
    for i, e in enumerate(ends):
        if split is not None and bool(z["held_out"][i]) != (split == "eval"):
            continue
        s = slice(e - z["lengths"][i], e)
        out.append(dict(layouts=z["layouts"][i], first=int(z["first"][i]), actions=z["actions"][s], seats=z["seats"][s],
                        winner=int(z["winner"][i]), held_out=bool(z["held_out"][i])))
    return out


if __name__ == "__main__":
    export()

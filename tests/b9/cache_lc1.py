"""Build the B7 public feature cache (tests/b7/fie/cache.py write_public, same schema) for a league dump part.

League parts (dump group lc1) skip missing records, so game ids are a subset of [first, end). cache.raw_data asserts a
gapless range; editing cache.py would change its schema hash and orphan the existing 20 GB cache, so this wrapper
replaces only that check with: ids unique, inside [first, end), count == games, and the card's skipped count matches.
Every other check (hashes, key order, event length, geometry) is cache.py's own.

  cache_lc1.py <part>     e.g. lc1-a  (reads build/b7/raw/<part>.*, writes build/b7/cache/<schema>/<part>)
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "D:/junqi-lab-b9/tests/b7/fie")
import cache  # noqa: E402

_orig_arange = np.arange


def main():
    part = sys.argv[1]
    assert part.startswith("lc1-")
    meta = cache.read((cache.RAW / part).with_suffix(".json"))
    keys = np.fromfile((cache.RAW / part).with_suffix(".keys"), "<i4").reshape(-1, 5)
    ids = np.unique(keys[:, 0])
    assert len(ids) == meta["games"] and meta["games"] + meta["skipped"] == meta["end"] - meta["first"]
    assert ids[0] >= meta["first"] and ids[-1] < meta["end"]

    real = cache.raw_data

    def raw_data(p):
        # cache.raw_data compares np.unique(keys[:,0]) with np.arange(first, end); give it the dumped id set instead.
        def arange(*a, **k):
            if len(a) == 2 and a == (meta["first"], meta["end"]) and not k:
                return ids
            return _orig_arange(*a, **k)
        cache.np.arange = arange
        try:
            return real(p)
        finally:
            cache.np.arange = _orig_arange

    cache.raw_data = raw_data
    # The existing cache was written from an LF checkout; schema() hashes tape.py bytes, so a CRLF checkout of the same
    # content gives another key. Pin the existing key only when the line-ending-normalised content is identical.
    from hashlib import sha256
    tape_lf = Path(cache.tape.__file__).read_bytes().replace(b"\r\n", b"\n")
    assert sha256(tape_lf).hexdigest().startswith("fed6f7b67bdda1a3"), "tape.py content differs from the cached schema"
    assert cache.schema().endswith("-b1a218ceec632cbb"), "cache writer differs from the cached schema"
    cache.schema = lambda: "fed6f7b67bdda1a3-b1a218ceec632cbb"
    cache.write_public(part)
    print('{"check":"cache","part":"%s","roots":%d,"games":%d,"dir":"%s"}'
          % (part, len(keys), len(ids), cache.directory(part).as_posix()))


if __name__ == "__main__":
    main()

"""Read the packed F1a JQVS0001 contract without logging sample contents."""
import hashlib
import struct

import numpy as np

HEADER = struct.Struct("<8sIQI")


def row_dtype(width):
    return np.dtype([
        ("x", "<f4", (width,)), ("score", "<f4"), ("remaining", "<i2"),
        ("ts", "i1"), ("stage", "u1"), ("family", "<u4"), ("source", "u1"),
        ("seat", "u1"), ("ply", "<u2"),
    ])


def read_samples(path, schema, source):
    data = path.read_bytes()
    if len(data) < HEADER.size:
        raise ValueError("truncated F1 sample header")
    magic, width, actual, count = HEADER.unpack_from(data)
    if magic != b"JQVS0001" or not 1 <= width <= 256 or actual != schema:
        raise ValueError("F1 sample schema mismatch")
    dtype = row_dtype(width)
    if count == 0 or len(data) != HEADER.size + count * dtype.itemsize:
        raise ValueError("invalid F1 sample length")
    rows = np.frombuffer(data, dtype, offset=HEADER.size, count=count)
    if (not np.all(np.isfinite(rows["x"])) or
            not np.all(np.isin(rows["score"], (0, 0.5, 1))) or
            not np.all(np.isin(rows["ts"], (-1, 0, 1))) or
            np.any(rows["remaining"] < -1) or np.any(rows["stage"] > 20) or
            np.any(rows["source"] != source) or np.any(rows["seat"] >= 4)):
        raise ValueError("invalid F1 sample fields")
    return rows, hashlib.sha256(data).hexdigest()


def labeled_rows(rows):
    """Return completed rows and the number of experiment-truncated rows removed."""
    keep = rows["remaining"] >= 0
    dropped = int(len(rows) - np.count_nonzero(keep))
    return (rows[keep] if dropped else rows), dropped

"""Read the little-endian JQVS0001 referee-side sample format."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from struct import Struct

HEADER = Struct("<8sIQI")
TAIL = "fhbBIBBH"


@dataclass(frozen=True)
class Sample:
    features: tuple
    score: float
    remaining: int
    ts_proof: int
    stage: int
    family: int
    source: int
    seat: int
    ply: int


def read_samples(path, *, schema_hash=None):
    """Return (feature count, schema hash, row count) and a row iterator."""
    data = Path(path).read_bytes()
    if len(data) < HEADER.size:
        raise ValueError("incomplete JQVS0001 header")
    magic, width, schema, count = HEADER.unpack_from(data)
    if magic != b"JQVS0001" or not 1 <= width <= 256 or schema == 0:
        raise ValueError("invalid JQVS0001 header")
    if schema_hash is not None and schema != schema_hash:
        raise ValueError("JQVS0001 feature schema mismatch")
    row = Struct(f"<{width}f{TAIL}")
    if len(data) != HEADER.size + count * row.size:
        raise ValueError("invalid JQVS0001 length")

    def samples():
        for values in row.iter_unpack(memoryview(data)[HEADER.size:]):
            sample = Sample(values[:width], *values[width:])
            if (not all(map(isfinite, sample.features)) or sample.score not in (0, 0.5, 1)
                    or sample.remaining < -1 or sample.ts_proof not in (-1, 0, 1)
                    or sample.stage > 20 or sample.source > 1 or sample.seat > 3):
                raise ValueError("invalid JQVS0001 row")
            yield sample

    return (width, schema, count), samples()

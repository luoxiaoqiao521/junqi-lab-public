"""Synthetic contract, held-out-family training, and Python/C++ parity checks."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments/f1"))

import numpy as np
from samples import HEADER, read_samples, row_dtype
from train import assess, bootstrap, encode_model, fit, logits, split

SCHEMA = 0xE6B56C50EABE411D
WIDTH = 256
OFFSETS = (0, 12)
ENGINE = Path("build/f1b_value.exe").resolve()


def rejects(path, schema=SCHEMA, source=0):
    try:
        read_samples(path, schema, source)
    except ValueError:
        return
    raise AssertionError("bad sample accepted")


def samples(path):
    rng = np.random.default_rng(72023)
    rows = np.zeros(8192, dtype=row_dtype(WIDTH))
    rows["x"][:, :24] = rng.integers(0, 3, size=(len(rows), 24))
    rows["x"][:, 24:] = rng.normal(size=(len(rows), WIDTH - 24))
    signal = rows["x"][:, 24]
    rows["score"] = np.where(signal > 0.1, 1, np.where(signal < -0.1, 0, 0.5))
    rows["ts"] = (2 * rows["score"] - 1).astype(np.int8)
    rows["remaining"][::4] = -1
    rows["stage"] = np.arange(len(rows)) % 21
    rows["family"] = np.arange(len(rows)) // 256
    rows["seat"] = np.arange(len(rows)) % 4
    rows["ply"] = np.arange(len(rows)) % 256
    raw = HEADER.pack(b"JQVS0001", WIDTH, SCHEMA, len(rows)) + rows.tobytes()
    path.write_bytes(raw)
    loaded, digest = read_samples(path, SCHEMA, 0)
    assert digest == hashlib.sha256(raw).hexdigest() and np.array_equal(loaded, rows)
    rejects(path, schema=SCHEMA ^ 1)
    rejects(path, source=1)
    for invalid in (raw[:-1], raw + b"\x00", raw[:10],
                    raw[:HEADER.size] + struct.pack("<f", float("nan")) + raw[HEADER.size + 4:]):
        path.write_bytes(invalid)
        rejects(path)
    path.write_bytes(raw)
    return loaded


def parity(scratch, model, features):
    feature_file, model_file = scratch / "inputs.bin", scratch / "model.bin"
    feature_file.write_bytes(features.astype("<f4").tobytes())
    manifest = b"synthetic fixture"
    weights = encode_model(model, SCHEMA, manifest)
    model_file.write_bytes(weights)
    command = [ENGINE, model_file, f"{SCHEMA:x}", str(WIDTH), feature_file]
    output = subprocess.check_output(command, text=True).splitlines()
    assert output[0] == hashlib.sha256(manifest).hexdigest()
    predicted = np.exp(-np.logaddexp(0, -logits(model, features)))
    native = np.asarray(output[2:], dtype=float)
    assert native.shape == predicted.shape
    diff = float(np.max(np.abs(native - predicted)))
    assert diff <= 1e-5, diff
    p50, p99 = map(float, output[1].split())
    for index, value in ((2, f"{SCHEMA ^ 1:x}"), (3, str(WIDTH - 1))):
        bad = command.copy()
        bad[index] = value
        assert subprocess.run(bad, capture_output=True).returncode == 1
    for invalid in (weights[:-1], weights + b"\x00", b"badmagic" + weights[8:],
                    weights[:-4] + struct.pack("<f", float("inf"))):
        model_file.write_bytes(invalid)
        assert subprocess.run(command, capture_output=True).returncode == 1
    return {"samples": len(native), "max_error": diff, "p50_us": p50, "p99_us": p99,
            "latency_gate": p99 <= 50, "model_sha256": hashlib.sha256(weights).hexdigest()}


def main():
    started = time.monotonic()
    with tempfile.TemporaryDirectory(dir=Path("build").resolve(), prefix="f1b-") as temp:
        scratch = Path(temp)
        rows = samples(scratch / "samples.bin")
        train, test = split(rows)
        assert not np.intersect1d(train["family"], test["family"]).size
        assert len(train) + len(test) == len(rows)
        assert np.array_equal(split(rows)[1], test)
        assert bootstrap(np.array([1.0, -1.0]), np.array([0, 1])) == [-1.0, 1.0]
        model, baseline = fit(train, OFFSETS)
        study = assess(model, baseline, test, OFFSETS, primary=True)
        assert study["gate"]
        reversed_test = test.copy()
        reversed_test["score"] = 1 - test["score"]
        assert not assess(model, baseline, reversed_test, OFFSETS, primary=True)["gate"]
        repeats = (4096 + len(test) - 1) // len(test)
        report = parity(scratch, model, np.tile(test["x"], (repeats, 1))[:4096])
    report.update(seconds=time.monotonic() - started, synthetic=study, blocks=1)
    print(json.dumps(report))
    return 0 if report["latency_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

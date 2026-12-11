"""Train and evaluate F1b generation zero under the shared CPU lock."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import time

import numpy as np
import torch
from torch import nn

from samples import labeled_rows, read_samples

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "data/derived/f1"
BUILD = ROOT / "build/f1"
SEED = 120805
EPOCHS = 12
BATCH = 1024
BOOTSTRAPS = 10_000


def split(rows):
    families = np.unique(rows["family"])
    if len(families) < 3:
        raise ValueError("F1 needs at least three independent families")
    count = max(2, (len(families) + 4) // 5)
    heldout = np.random.default_rng(SEED).permutation(families)[:count]
    test = np.isin(rows["family"], heldout)
    return rows[~test], rows[test]


def material(rows, team0_start, team1_start):
    x = rows["x"]
    if (min(team0_start, team1_start) < 0 or max(team0_start, team1_start) + 12 > x.shape[1]
            or abs(team0_start - team1_start) < 12):
        raise ValueError("invalid F1 material feature offsets")
    # A single scalar, counting each surviving piece equally.
    return ((x[:, team0_start:team0_start + 12].sum(axis=1)
             - x[:, team1_start:team1_start + 12].sum(axis=1)) / 50).reshape(-1, 1)


def fit(train, offsets):
    train, _ = labeled_rows(train)
    if not len(train):
        raise ValueError("F1 training requires completed sample rows")
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)
    x = torch.from_numpy(train["x"].copy())
    y = torch.from_numpy(train["score"].copy()).reshape(-1, 1)
    count_diff = torch.from_numpy(material(train, *offsets))
    net = nn.Sequential(nn.Linear(x.shape[1], 128), nn.ReLU(), nn.Linear(128, 64),
                        nn.ReLU(), nn.Linear(64, 1))
    baseline = nn.Linear(1, 1)
    nn.init.zeros_(baseline.weight)
    nn.init.zeros_(baseline.bias)
    opt = torch.optim.Adam(net.parameters(), lr=0.001)
    loss_fn = nn.BCEWithLogitsLoss()
    deadline = time.monotonic() + 18 * 60
    for _ in range(EPOCHS):
        for idx in torch.randperm(len(x)).split(BATCH):
            if time.monotonic() >= deadline:
                raise ValueError("F1 training exceeded its short-run time budget")
            opt.zero_grad()
            loss_fn(net(x[idx]), y[idx]).backward()
            opt.step()
    # This one-feature convex objective fits independently on the same training rows.
    convex = torch.optim.LBFGS(baseline.parameters(), max_iter=100, line_search_fn="strong_wolfe")

    def closure():
        convex.zero_grad()
        loss = loss_fn(baseline(count_diff), y)
        loss.backward()
        return loss

    convex.step(closure)
    return net.eval(), baseline.eval()


def logits(model, x):
    with torch.inference_mode():
        return np.concatenate([
            model(torch.from_numpy(batch.copy())).numpy().ravel()
            for batch in np.array_split(x, (len(x) + BATCH - 1) // BATCH)
        ]).astype(np.float64)


def losses(logit, target):
    return np.logaddexp(0, logit) - logit * target


def bootstrap(delta, families):
    _, group = np.unique(families, return_inverse=True)
    counts = np.bincount(group)
    totals = np.bincount(group, weights=delta)
    rng = np.random.default_rng(SEED + 1)
    estimates = []
    for _ in range(0, BOOTSTRAPS, 100):
        draws = rng.integers(len(counts), size=(100, len(counts)))
        estimates.extend(totals[draws].sum(axis=1) / counts[draws].sum(axis=1))
    return np.quantile(estimates, (0.025, 0.975)).tolist()


def direction(logit, verdict):
    proven = verdict != 0
    return {"agree": int(np.sum(np.sign(logit[proven]) == verdict[proven])),
            "proven": int(np.sum(proven)), "total": len(verdict)}


def assess(net, baseline, rows, offsets, primary):
    rows, _ = labeled_rows(rows)
    if not len(rows):
        raise ValueError("F1 evaluation requires completed sample rows")
    z = logits(net, rows["x"])
    b = logits(baseline, material(rows, *offsets))
    target = rows["score"]
    values = np.exp(-np.logaddexp(0, -z))
    v_loss, b_loss = losses(z, target), losses(b, target)
    if not np.all(np.isfinite(v_loss)) or not np.all(np.isfinite(b_loss)):
        raise ValueError("non-finite F1 evaluation")
    result = {"rows": len(rows), "families": len(np.unique(rows["family"])),
              "loss": float(v_loss.mean()), "baseline_loss": float(b_loss.mean()),
              "ts": direction(z, rows["ts"])}
    if primary:
        interval = bootstrap(v_loss - b_loss, rows["family"])
        result["delta_interval_95"] = interval
        result["gate"] = result["loss"] < result["baseline_loss"] and interval[1] < 0
        result["calibration"] = []
        for stage in np.unique(rows["stage"]):
            mask = rows["stage"] == stage
            result["calibration"].append({"stage": int(stage), "rows": int(mask.sum()),
                                          "predicted": float(values[mask].mean()),
                                          "observed": float(target[mask].mean())})
    return result


def encode_model(net, schema, manifest):
    width = net[0].in_features
    header = struct.pack("<8sIQ32s", b"JQVE0001", width, schema, hashlib.sha256(manifest).digest())
    flat = [part.detach().numpy().astype("<f4") for part in net.parameters()]
    if not all(np.all(np.isfinite(part)) for part in flat):
        raise ValueError("non-finite F1 model")
    return header + b"".join(part.tobytes() for part in flat)


def local_samples(paths, directory, schema, source):
    resolved = [path.resolve() for path in paths]
    if len(set(resolved)) != len(paths) or any(not p.is_relative_to(directory) for p in resolved):
        raise ValueError("duplicate F1 sample input or input outside its source directory")
    parts, digests = zip(*(read_samples(p, schema, source) for p in resolved))
    if len(set(digests)) != len(paths):
        raise ValueError("duplicate F1 sample block")
    rows, truncated = labeled_rows(np.concatenate(parts))
    return rows, list(digests), truncated


def save_run(out, manifest, weights, result):
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".f1b-") as temp:
        staging = Path(temp) / "run"
        staging.mkdir()
        (staging / "manifest.json").write_bytes(manifest)
        (staging / "value.bin").write_bytes(weights)
        (staging / "metrics.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
        staging.rename(out)


def run(args):
    started = time.monotonic()
    out = args.out.resolve()
    if not out.is_relative_to(PRIVATE) or out.exists():
        raise ValueError("F1 output must be a new directory under data/derived/f1")
    rows, digests, human_truncated = local_samples(args.human, PRIVATE, args.schema, 0)
    train, test = split(rows)
    selfplay, selfplay_digests, selfplay_truncated = local_samples(args.selfplay, BUILD, args.schema, 1)
    _, selfplay_test = split(selfplay)
    if test.dtype != selfplay_test.dtype:
        raise ValueError("F1 train and self-play feature widths differ")
    offsets = args.material_starts
    manifest = json.dumps({
        "sample_sha256": digests, "schema": args.schema, "seed": SEED, "epochs": EPOCHS,
        "batch": BATCH, "material_starts": offsets, "torch": torch.__version__,
        "numpy": np.__version__, "training_families": np.unique(train["family"]).tolist(),
    }, sort_keys=True).encode("utf-8")
    net, baseline = fit(train, offsets)
    result = {"human_holdout": assess(net, baseline, test, offsets, primary=True),
              "selfplay_holdout": assess(net, baseline, selfplay_test, offsets, primary=False),
              "train_rows": len(train), "train_families": len(np.unique(train["family"])),
              "human_blocks": len(digests), "selfplay_blocks": len(selfplay_digests),
              "human_truncated_rows": human_truncated, "selfplay_truncated_rows": selfplay_truncated}
    weights = encode_model(net, args.schema, manifest)
    result["seconds"] = time.monotonic() - started
    result["manifest_sha256"] = hashlib.sha256(manifest).hexdigest()
    result["model_sha256"] = hashlib.sha256(weights).hexdigest()
    save_run(out, manifest, weights, result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--human", type=Path, nargs="+", required=True, metavar="BLOCK")
    p.add_argument("--selfplay", type=Path, nargs="+", required=True, metavar="BLOCK")
    p.add_argument("--schema", type=lambda s: int(s, 16), required=True)
    p.add_argument("--material-starts", type=int, nargs=2, required=True, metavar=("TEAM0", "TEAM1"))
    p.add_argument("--out", type=Path, required=True)
    try:
        result = run(p.parse_args())
    except (OSError, ValueError, RuntimeError) as error:
        # OSError can expose a private input path. Internal training failures also fail closed.
        p.exit(2, "F1 input/output failure or invalid experiment\n" if isinstance(error, OSError)
               else ("F1 training runtime failure\n" if isinstance(error, RuntimeError) else str(error) + "\n"))
    print(json.dumps(result, allow_nan=False))
    return 0 if result["human_holdout"]["gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

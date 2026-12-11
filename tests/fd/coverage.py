"""Audit frozen F1 coverage and V0 loss. All output is aggregate."""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/fd"
sys.path.insert(0, str(ROOT / "experiments/f1"))
from samples import read_samples
from train import SEED, logits, losses, material, split

SCHEMA = 0x4BE7C0A1FBB579E1
TURN, ACTIVE, REVEAL = slice(78, 82), slice(82, 86), 88
V0_SHA = "e32c3897357849f86e2eafab067ddc49b8ce628d4676ca83cd95305ca66daee7"
# Five decimal places from the F1b-2 receipt.
REPORTED_BASELINE = {"human_holdout": "0.57763", "selfplay_holdout": "0.58560"}


def digest(data):
    return sha256(data).hexdigest()


def read_block(directory, profile, source):
    rows, seal = read_samples(directory / "positions.jqvs", SCHEMA, source)
    manifest = json.loads((directory / "positions.json").read_bytes())
    assert len(rows) == manifest["rows"] and seal == manifest["sample_sha256"]
    assert digest(profile.read_bytes()) == manifest["rules_file_sha256"]
    return rows, manifest


def seats(rows):
    turn, active = rows["x"][:, TURN], rows["x"][:, ACTIVE]
    assert np.all(np.isin(turn, (0, 1))) and np.all(turn.sum(axis=1) == 1)
    assert np.all(np.isin(active, (0, 1))) and np.all(active[turn == 1] == 1)
    seat = turn.argmax(axis=1)
    count = active.sum(axis=1).astype(int)
    assert np.all(seat == rows["seat"]) and np.all(np.isin(count, (2, 3, 4)))
    return seat, count


def row_counts(rows):
    seat, count = seats(rows)
    table = [[int(np.count_nonzero((count == n) & (seat == s))) for s in range(4)]
             for n in (4, 3, 2)]
    assert sum(map(sum, table)) == len(rows)
    return table


def human_directions(teacher, rows, train_families, manifest, native, profile):
    packed = teacher.read_bytes()
    assert digest(packed) == manifest["teacher_sha256"]
    games = Counter()
    counts = Counter()
    request = []
    start, aligned = 0, True
    for row in gzip.decompress(packed).splitlines():
        case = json.loads(row)
        family, first, ccw, reveal, result, ply, tape = (
            case[k] for k in ("family", "first", "ccw", "reveal_profile", "result", "plies", "tape"))
        assert first in range(4) and ccw in (0, 1) and isinstance(reveal, int)
        reveals_flag = int(reveal == 1)  # F1a enables the rule only for a confirmed request.
        split_name = "train" if family in train_families else "holdout"
        key = (split_name, "ccw" if ccw else "cw", reveals_flag)
        games[key] += 1
        end = start + 2 * ((ply + 3) // 4)
        aligned = (aligned and end <= len(rows)
                   and np.all(rows["family"][start:end] == family)
                   and np.all(rows["x"][start:end, REVEAL] == reveals_flag))
        counts[key] += end - start
        start = end
        request.append(f"{family} {first} {int(ccw)} {reveal} {result} {ply} {tape}\n".encode("ascii"))
    assert sum(games.values()) == manifest["games"]
    verified = False
    with TemporaryDirectory(dir=WORK) as staging:
        sample = Path(staging) / "replayed.jqvs"
        if aligned and start == len(rows):
            try:
                proc = subprocess.run([native, sample, "human", profile], input=b"".join(request),
                                      capture_output=True, timeout=240)
                verified = (proc.returncode == 0 and sample.is_file()
                            and digest(sample.read_bytes()) == manifest["sample_sha256"])
            except (OSError, subprocess.TimeoutExpired):
                pass
    keys = [(part, d, r) for part in ("train", "holdout") for d in ("cw", "ccw") for r in (0, 1)]
    return [{"split": part, "direction": d, "reveal": r, "games": games[part, d, r],
             "rows": counts[part, d, r] if verified else None} for part, d, r in keys], verified


def score_v0(rows, native, model_path, manifest_sha):
    with TemporaryDirectory(dir=WORK) as staging:
        features = Path(staging) / "input.bin"
        features.write_bytes(rows["x"].tobytes())
        proc = subprocess.run([native, model_path, f"{SCHEMA:x}", "89", features],
                              capture_output=True, timeout=90, check=True)
    model_seal, _, *values = proc.stdout.decode("ascii").splitlines()
    p = np.asarray(values, dtype=np.float64)
    assert model_seal == manifest_sha and len(p) == len(rows) and np.all((0 < p) & (p < 1))
    return losses(np.log(p) - np.log1p(-p), rows["score"])


def fit_material(train, offsets):
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)
    x = torch.from_numpy(material(train, *offsets))
    y = torch.from_numpy(train["score"].copy()).reshape(-1, 1)
    model = nn.Linear(1, 1)
    nn.init.zeros_(model.weight)
    nn.init.zeros_(model.bias)
    optimizer = torch.optim.LBFGS(model.parameters(), max_iter=100, line_search_fn="strong_wolfe")
    loss_fn = nn.BCEWithLogitsLoss()

    def closure():
        optimizer.zero_grad()
        loss = loss_fn(model(x), y)
        loss.backward()
        return loss

    optimizer.step(closure)
    return model.eval()


def holdout_loss(rows, v0, baseline):
    seat, _ = seats(rows)
    groups = []
    for s in range(4):
        mask = seat == s
        count = int(mask.sum())
        groups.append(dict(seat=s, rows=count, v0=float(v0[mask].mean()) if count else None,
                           baseline=float(baseline[mask].mean()) if count else None))
    return groups


def evaluate(train, holdouts, native, manifest):
    model_path = manifest.with_name("value.bin")
    manifest_bytes = manifest.read_bytes()
    model_manifest = json.loads(manifest_bytes)
    assert digest(model_path.read_bytes()) == V0_SHA and model_manifest["schema"] == SCHEMA
    assert model_manifest["numpy"] == np.__version__ and model_manifest["torch"] == torch.__version__
    offsets = model_manifest["material_starts"]
    baseline = fit_material(train, offsets)
    metrics = json.loads(manifest.with_name("metrics.json").read_bytes())
    totals, results = {}, {}
    for name, rows in holdouts.items():
        b = losses(logits(baseline, material(rows, *offsets)), rows["score"])
        b_mean = float(b.mean())
        expected = REPORTED_BASELINE[name]
        if f"{b_mean:.5f}" != expected:
            sys.exit(json.dumps(dict(baseline_mismatch=name, actual=b_mean, expected=float(expected),
                                     delta=b_mean - float(expected))))
        assert len(rows) == metrics[name]["rows"] and f"{metrics[name]['baseline_loss']:.5f}" == expected
        v = score_v0(rows, native, model_path, digest(manifest_bytes))
        assert abs(v.mean() - metrics[name]["loss"]) < 1e-6
        totals[name] = dict(v0=float(v.mean()), baseline=b_mean, published_baseline=float(expected),
                            baseline_delta=float(b_mean - metrics[name]["baseline_loss"]))
        results[name] = holdout_loss(rows, v, b)
    params = dict(weight=baseline.weight.item(), bias=baseline.bias.item())
    (WORK / "material-baseline.json").write_text(json.dumps(params, allow_nan=False) + "\n", encoding="ascii")
    return totals, results


def audit(args):
    started = perf_counter()
    WORK.mkdir(parents=True, exist_ok=True)
    human_rules = ROOT / "config/ruleset.json"
    selfplay_rules = ROOT / "config/ruleset-selfplay.json"
    human, manifest = read_block(args.frozen / "data/derived/f1", human_rules, 0)
    selfplay, self_manifest = read_block(args.frozen / "build/f1", selfplay_rules, 1)
    train, heldout = split(human)
    unused, self_heldout = split(selfplay)
    by_stage = {name: row_counts(rows) for name, rows in (
        ("human_train", train), ("human_holdout", heldout), ("human_total", human),
        ("selfplay_unused", unused), ("selfplay_holdout", self_heldout), ("selfplay_total", selfplay))}
    train_families = np.unique(train["family"])
    native = args.archive_root / "build"
    teacher = args.archive_root / "data/derived/chain-h/teacher.jsonl.gz"
    directions, verified = human_directions(teacher, human, frozenset(train_families), manifest,
                                            native / "f1a_positions.exe", human_rules)
    rules = json.loads(selfplay_rules.read_bytes())["experimental"]
    assert len(self_manifest["rule_hashes"]) == 1
    self_direction = dict(direction=rules["turn.order"], reveal=int(selfplay["x"][0, REVEAL]),
                          games=self_manifest["games"], rows=len(selfplay))
    assert np.all(selfplay["x"][:, REVEAL] == self_direction["reveal"])
    model_path = args.frozen / "data/derived/f1/v0/manifest.json"
    model_manifest = json.loads(model_path.read_bytes())
    assert model_manifest["sample_sha256"] == [manifest["sample_sha256"]] and model_manifest["seed"] == SEED
    assert train_families.tolist() == model_manifest["training_families"]
    totals, evals = evaluate(train, dict(human_holdout=heldout, selfplay_holdout=self_heldout),
                             native / "f1b_value.exe", model_path)
    return dict(row_order=[4, 3, 2], seat_order=[0, 1, 2, 3], coverage=by_stage, human_directions=directions,
                human_byte_match=verified, selfplay_direction=self_direction, totals=totals, holdout=evals,
                seconds=perf_counter() - started)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", type=Path, required=True, metavar="ROOT")
    parser.add_argument("--archive-root", type=Path, required=True, metavar="ROOT")
    try:
        print(json.dumps(audit(parser.parse_args()), allow_nan=False))
    except Exception:
        sys.exit("FD aggregate audit failed")

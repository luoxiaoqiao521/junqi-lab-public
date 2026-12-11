"""Recompute layout intervals and independent per-root verdicts from sealed BC pairs."""

from collections import Counter
from hashlib import sha256
import json
from math import log
from pathlib import Path
from statistics import mean
import sys

import numpy as np

from analysis import team_score
from formal import NOMINATIONS, validate
from pilot import WORK, atomic, digest, settings
from run_job import seals

CLASSES = ("B", "C", "D", "E", "BCD")
SUMMARY = WORK / "formal-analysis.json"


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def sealed_panel(mode, groups, allow_timeout=False):
    result = []
    for group in groups:
        folder = WORK / f"{mode}-{group}"
        spec = json.loads(folder.with_suffix(".json").read_bytes())
        blocks = spec["blocks"]
        manifest, _ = seals(folder / "manifest.jsonl", len(blocks))
        if not allow_timeout:
            assert len(manifest) == len(blocks), f"incomplete {mode} group {group}"
        elif len(manifest) != len(blocks):
            errors = rows(folder / "quarantine.jsonl")
            assert len(errors) == 1 and errors[0]["reason"] == "timeout", "retest incomplete without timeout"
        assert sorted(manifest) == list(range(len(manifest))), "noncontiguous sealed panel"
        for i, checksum in sorted(manifest.items()):
            path = folder / f"block-{i:06d}.bin"
            assert digest(path) == checksum
            records = rows(path)
            assert len(records) == blocks[i]["stop"]-blocks[i]["start"]
            result.extend(records)
    return result


def legs(root, lineup, secondary=False):
    pairs = [root["v3"]] if lineup == "v3" else root["heuristic"]
    if secondary:
        if lineup == "v3":
            return [(pairs[0][0], root["second_v3"])]
        return [(pair[0], other) for pair, other in zip(pairs, root["second_heuristic"], strict=True)]
    return pairs


def paired_score(pairs, actor):
    values = [team_score(a, actor)-team_score(b, actor) for a, b in pairs]
    unknown = sum(leg[0] == 4 for pair in pairs for leg in pair)
    return mean(values), 50*unknown/len(pairs), unknown


def primary_mean(root):
    return paired_score(root["heuristic"], root["actor"])[0]


def nominate(games, cfg):
    candidates = [dict(seed=game["seed"], ply=root["ply"], family=game["family"], k8=primary_mean(root))
                  for game in games for root in game["roots"] if "heuristic" in root]
    negatives = sorted((row for row in candidates if row["k8"] < 0),
                       key=lambda row: (row["k8"], row["seed"], row["ply"]))
    positives = sorted((row for row in candidates if row["k8"] > 0),
                       key=lambda row: (-row["k8"], row["seed"], row["ply"]))
    assert cfg["retest_negative"] == 2*cfg["retest_positive"]
    quota = min(len(negatives)//2, len(positives), cfg["retest_positive"])
    requests = []
    for i in range(quota):
        requests.extend([dict(row, tail="negative") for row in negatives[2*i:2*i+2]])
        requests.append(dict(positives[i], tail="positive"))
    return dict(schema="BC-NOM1", requests=requests, negative=2*quota, positive=quota,
                formal_manifests=[digest(WORK / f"formal-{i}/manifest.jsonl") for i in range(3)])


def cluster_interval(games, indices, draws, label, lineup, secondary, alpha):
    stats = np.zeros((len(indices), 4))
    for game in games:
        group = stats[indices[game["family"]]]
        for root in game["roots"]:
            if "heuristic" not in root or root["class"] not in label or (secondary and "second_capture" not in root):
                continue
            value, radius, unknown = paired_score(legs(root, lineup, secondary), root["actor"])
            group += (value, radius, 1, unknown)
    total, _, size, unknown = stats.sum(axis=0)
    support = int(np.count_nonzero(stats[:, 2]))
    if not size:
        return dict(roots=0, supporting_layouts=0)
    draws_total = draws @ stats
    valid = draws_total[draws_total[:, 2] > 0]
    result = dict(roots=int(size), supporting_layouts=support, mean_pp=float(total/size), truncations=int(unknown))
    if support >= 2 and len(valid) >= 0.95*len(draws):
        point, radius, count, _ = valid.T
        result["ci_pp"] = [float(np.quantile((point-radius)/count, alpha/2)),
                           float(np.quantile((point+radius)/count, 1-alpha/2))]
    else:
        result["ci_pp"] = None
    return result


def decision(ci, delta):
    if ci is None:
        return "undecided"
    lower, upper = ci
    if lower > 0:
        return "positive"
    if upper < 0:
        return "negative"
    return "equivalent" if lower >= -delta/2 and upper <= delta/2 else "undecided"


def formal_results(games, cfg):
    families = sorted({game["family"] for game in games})
    indices = {family: i for i, family in enumerate(families)}
    weights = np.full(len(families), 1/len(families))
    draws = np.random.default_rng(cfg["bootstrap_seed"]).multinomial(len(families), weights, cfg["bootstrap_draws"])
    alpha = 1-cfg["confidence"]
    result = {}
    for arm, secondary in (("quiet", False), ("capture", True)):
        lineups = {}
        for lineup in ("heuristic", "v3"):
            summaries = {}
            for label in CLASSES:
                row = cluster_interval(games, indices, draws, label, lineup, secondary, alpha)
                row["verdict"] = decision(row.get("ci_pp"), cfg["delta_pp"])
                summaries[label] = row
            lineups[lineup] = summaries
        result[arm] = lineups
    return result


def divergence(p, q):
    return (p*log(p/q) if p else 0) + ((1-p)*log((1-p)/(1-q)) if p < 1 else 0)


def kl_endpoint(p, radius, edge):
    inside, outside = p, edge
    for _ in range(56):
        middle = (inside+outside)/2
        if middle in (0, 1):
            break
        if divergence(p, middle) <= radius:
            inside = middle
        else:
            outside = middle
    # Outward rounding keeps valid limits conservative.
    return outside


def root_interval(value, unknown_bound, n, alpha):
    radius = log(2/alpha)/n
    lo = (max(-100, value-unknown_bound)+100)/200
    hi = (min(100, value+unknown_bound)+100)/200
    return [200*kl_endpoint(lo, radius, 0)-100, 200*kl_endpoint(hi, radius, 1)-100]


def split(family, cfg):
    token = sha256(f"{cfg['split_seed']}:{family}".encode("ascii")).digest()
    return "held_out" if int.from_bytes(token[:8]) % cfg["held_out_modulus"] == 0 else "fix"


def retest_results(retests, nomination, cfg):
    requests = nomination["requests"]
    assert 0 < len(retests) <= len(requests) and len(retests) % 3 == 0
    results = []
    for request, root in zip(requests, retests):
        assert (root["seed"], root["ply"]) == (request["seed"], request["ply"])
        k64, unknown_bound, unknown = paired_score(root["heuristic"], root["actor"])
        ci = root_interval(k64, unknown_bound, cfg["retest_repeats"], 1-cfg["confidence"])
        verdict = "blunder" if ci[1] < 0 else "good_capture" if ci[0] > 0 else "unconfirmed"
        results.append(dict(request, k64=k64, ci_pp=ci, truncations=unknown, verdict=verdict,
                            split=split(request["family"], cfg), category=root["class"]))
    summaries = {}
    for tail in ("negative", "positive"):
        group = [row for row in results if row["tail"] == tail]
        k8, k64 = (mean(row[score] for row in group) for score in ("k8", "k64"))
        summaries[tail] = dict(roots=len(group), k8_mean_pp=k8, k64_mean_pp=k64,
                               shrinkage_pp=abs(k8)-abs(k64), sign_changes=sum(r["k8"]*r["k64"] < 0 for r in group))
    counts = Counter((row["split"], row["verdict"]) for row in results)
    return dict(cases=results, tails=summaries, counts={f"{part}:{verdict}": n for (part, verdict), n in counts.items()})


if __name__ == "__main__":
    cfg = settings()
    validate(cfg)
    formal = sealed_panel("formal", range(3))
    if sys.argv[1:] == ["nominate"]:
        if NOMINATIONS.exists():
            raise SystemExit("BC nominations already frozen")
        atomic(NOMINATIONS, nominate(formal, cfg))
    elif sys.argv[1:] == ["class-means"]:
        print(json.dumps(formal_results(formal, cfg), indent=2))
    else:
        raise SystemExit("usage: verdicts.py {nominate|class-means}")

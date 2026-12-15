"""Rebuild the frozen folds locally. No record keys, paths or rows in persisted output."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import gzip
import json
from pathlib import Path
import subprocess

from audit_human_timing import sanitized_tape
from c3_layout_calibration import Book
import c3_layout_data as c3
from chain_h_formats import qq_game
import chain_h_intake as h1
import chain_h_sources as sources
from records import PIN, external
from serial_replay_intake import hashes

ROOT = c3.ROOT
MAIN = Path(subprocess.check_output(
    ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT, text=True).strip()).parent
DATA = ROOT / "data/derived"
C3 = DATA / "c3-human-layout-prior"
LIB = DATA / "layout-lib/layouts.txt"
BB = MAIN / "build/bb-behaviour-likelihood/model.json"
TEACHER = DATA / "chain-h/teacher.jsonl.gz"
MODES = ("dark", "double_open")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def layout_library(native):
    manifest = json.loads((LIB.parent / "manifest.json").read_bytes())
    require(digest(LIB) == "cbe65b2796a5d9ca8ebf63333046b7e6c3468cc404f192a48be7886c79265346", "library pin")
    rows = {bytes(map(int, line.split())) for line in LIB.read_bytes().splitlines()}
    require(len(rows) == manifest["unique_layouts"] == 1615, "library count")
    require(all(len(row) == 25 and native.dll.bd_valid(row) for row in rows), "library validation")
    return rows


def human_priors(native):
    roots = sources.ROOTS[:2]
    families, tables, counts = c3.collect(roots, native)
    groups, mapping = c3.source_components(families)
    components = c3.seat_templates(families, tables, mapping, len(groups))
    original = json.loads((C3 / "hygiene.json").read_bytes())
    require(counts["counts"] == original["counts"] and list(map(list, groups)) == original["groups"], "C3 groups")
    folds = json.loads((C3 / "calibration.json").read_bytes())["folds"]
    require(len(folds) == len(groups) == 9, "C3 folds")
    priors = []
    for i, fold in enumerate(folds):
        pool = [k for k in range(len(groups)) if k != i]
        train, test, dropped = c3.matched_split(components, pool, [i], native.mirror)
        require((fold["outer"], fold["confirmation"], fold["training"], fold["purged"]) ==
                (i + 1, list(groups[i]), len(train), dropped), "C3 split")
        require(len(test) == fold["templates"] + fold["duplicate_confirmation"], "C3 test")
        priors.append((fold["alpha"], Book([row for _, row in train]).marginals))
    membership = {family: mapping[next(iter(buckets))] for family, buckets in families.items()}
    return membership, priors


def behaviour():
    require(digest(BB) == "e48ed3ffc6c91538a232d54f33dfaefe869c8241da0284e5e4cbed43fbba62e5", "BB pin")
    model = json.loads(BB.read_bytes())
    require(model["version"] == 1 and model["seals"]["human"] == digest(TEACHER), "BB training seal")
    folds = {}
    for line in gzip.decompress(TEACHER.read_bytes()).splitlines():
        game = json.loads(line)
        record = qq_game(bytes.fromhex(game["tape"]))
        family, _ = hashes(record.board, record.moves)
        folds[family] = game["family"] % 5
    require(len(folds) == 913 and [list(folds.values()).count(i) for i in range(5)] == model["fold_games"],
            "BB omitted family counts")
    return folds, model["weights"]


@dataclass
class Game:
    mode: str
    tape: bytes
    fold: int
    model: int
    plies: int
    contacts: int


def inspect_group(native, rows, label, stats, library, excluded, membership, models):
    counts = stats[label]
    counts["seen"] += 1
    # H1 groups by trajectory. Prefer a full matching tape over an incomplete duplicate.
    best = max(rows, key=lambda item: (item[0][0], item[0][1]))
    (status, plies, contacts), layouts, tape, family, bucket = best
    if status < 2:
        counts["incomplete"] += 1
        return None
    counts.update(complete=1, plies=plies, contacts=contacts)
    counts[f"source_{bucket}"] += 1
    hits = [row for row in layouts if row in library]
    counts.update(overlap_seats=len(hits), overlap_games=int(bool(hits)))
    if label not in MODES:
        return None
    excluded.update(hits)
    fold = membership.get(c3.family_key(layouts, native.mirror), -1)
    counts["held_out"] += int(fold >= 0)
    counts["bb_held_out"] += int(family in models)
    if fold >= 0:
        counts[f"fold_{fold+1}"] += 1
    return Game(label, tape, fold, models.get(family, 5), plies, contacts)


def census(native):
    # As in RV2, read the main repository's local inputs in place, never through junctions.
    sources.ROOTS = tuple(MAIN / name for name in ("QIPAN", "junq", "Layout library", "data/raw"))
    membership, priors = human_priors(native)
    library = layout_library(native)
    models, weights = behaviour()
    stats, excluded, games = defaultdict(Counter), set(), []
    entries, _, _ = h1.catalog()
    local = set()
    for group in h1.groups(entries):
        qq = [item for item in group if item.format == "jgs"]
        if not qq:
            continue
        local.add(qq[0].trajectory)
        candidates = []
        for item in qq:
            tape = bytes.fromhex(item.wire.split()[2])
            counts, layouts = native.inspect_tape(tape)
            candidates.append((counts, layouts, tape, item.family, min(item.buckets)))
        game = inspect_group(native, candidates, h1.mode(qq), stats, library, excluded, membership, models)
        if game:
            games.append(game)
    for hex_tape in external().values():
        tape = bytes.fromhex(hex_tape)
        record = qq_game(tape)
        family, path = hashes(record.board, record.moves)
        stats["external_unknown"]["also_local"] += int(path in local)
        counts, layouts = native.inspect_tape(tape)
        inspect_group(native, [(counts, layouts, tape, family, 0)], "external_unknown", stats,
                      library, excluded, membership, models)
    expected = json.loads((DATA / "chain-h/h1-aggregate.json").read_bytes())["qq_rule_evidence"]["by_mode"]
    require(all(stats[k]["seen"] == row["games"] for k, row in expected.items()), "H1 population")
    require(stats["external_unknown"]["seen"] == 3235, "RV2 population")
    # One fixed library for every prediction. Per-game subtraction could itself signal hidden truth.
    remaining = library - excluded
    require(remaining and not remaining.intersection(excluded), "library exclusion")
    alpha, = {alpha for alpha, _ in priors}
    priors.append((alpha, Book(sorted(remaining)).marginals))
    return games, priors, weights, dict(by_source=stats, library_excluded=len(excluded), library_used=len(remaining),
                                       teaonly_sha256=PIN, bb_sha256=digest(BB), library_sha256=digest(LIB),
                                       c3_sha256=digest(C3 / "calibration.json"))

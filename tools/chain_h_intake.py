"""Census and native replay of local Junqi records. Emit aggregates only."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter

from audit_qq_archive import LIMIT, ROOT, SEAT_BLOCKS
from c3_human_layout_prior import peak_memory, write_bytes
from chain_h_formats import classify
from chain_h_sources import sources
from serial_replay_intake import hashes


OUTPUT = ROOT / "data/derived/chain-h"
ENGINE = ROOT / "build/chain_h_archive.exe"
RULES = ROOT / "config/ruleset.json"
FIELDS = ("grade", "plies", "result", "draw_tail", "quiet_after_70", "contact_after_70",
          "reveals", "first", "ccw", "c3grade", "profile")


def sanitized_tape(raw, events):
    result = bytearray(412)
    result[:10] = raw[:10]
    result[26:28] = raw[26:28]
    for block in SEAT_BLOCKS:
        result[block-28] = raw[block-28]
        result[block:block+30] = raw[block:block+30]
    for event in events:
        result.extend(event if event[0] == 95 else event[:5] + bytes(5))
    return result.hex()


@dataclass
class Candidate:
    format: str
    shape: str
    mode_field: str
    seq: int
    family: str | None = None
    trajectory: str | None = None
    c3_key: str | None = None
    layout: bytes | None = None
    bare_qq: bool = False
    wire: str | None = None
    modes: set = field(default_factory=set)
    expert_buckets: set = field(default_factory=set)
    buckets: set = field(default_factory=set)
    replay: dict = field(default_factory=dict)

    def add_source(self, source):
        self.modes.update(source.mode)
        self.buckets.add(source.bucket)
        if source.expert and source.mode == {"dark"}:
            self.expert_buckets.add(source.bucket)
        self.bare_qq |= not source.packed and source.extension == ".jgs" and self.format == "jgs"


def candidate(parsed, source, seq):
    item = Candidate(parsed.kind, parsed.shape, parsed.mode_field, seq, c3_key=parsed.content_key)
    if parsed.board:
        item.family, item.trajectory = hashes(parsed.board, parsed.moves)
    if parsed.kind == "jgs":
        item.wire = f"G {seq} {sanitized_tape(source.raw, parsed.events)}"
    elif parsed.kind == "jqh":
        pieces = (v for (x, y), rank in sorted(parsed.board.items()) for v in (x, y, rank))
        events = (v for row in parsed.events for v in row)
        item.wire = " ".join(map(str, ("H", seq, len(parsed.events), *pieces, *events)))
    elif parsed.shape == "single_layout":
        item.layout = parsed.layouts[0]
        item.wire = " ".join(map(str, ("L", seq, *parsed.layouts[0])))
    elif parsed.shape == "four_seat_replay_partial":
        item.family = sha256(b"".join(sorted(parsed.layouts))).hexdigest()
    return item


def catalog():
    accounts, counts = Counter(), defaultdict(Counter)
    rows = {}
    for source in sources(accounts):
        tally = counts[source.extension]
        tally["files"] += 1
        tally["packed" if source.packed else "loose"] += 1
        if not source.raw or len(source.raw) > LIMIT:
            tally["unreadable_or_size"] += 1
            continue
        key = sha256(source.raw).digest()
        if key not in rows:
            try:
                parsed = classify(source.raw, source.extension, source.companion)
                rows[key] = candidate(parsed, source, len(rows)+1)
            except (ValueError, KeyError):
                rows[key] = None
        else:
            tally["byte_duplicate"] += 1
        item = rows[key]
        if item is None:
            tally["unparsed"] += 1
            continue
        tally[item.shape] += 1
        tally["shape_extension_mismatch"] += item.format != source.extension[1:]
        tally[f"field_{item.mode_field}"] += "replay" in item.shape
        item.add_source(source)
    return [value for value in rows.values() if value is not None], counts, accounts


def native_replay(items):
    expected = {item.seq: item for item in items if item.wire}
    payload = "\n".join(item.wire for item in expected.values())+"\n"
    run = subprocess.run([ENGINE, RULES], input=payload.encode("ascii"), capture_output=True, timeout=300)
    if run.returncode:
        raise ValueError("native replay batch failed")
    rows = {}
    for line in run.stdout.splitlines():
        seq, *row = map(int, line.split())
        if seq in rows:
            raise ValueError("duplicate native intake response")
        rows[seq] = dict(zip(FIELDS, row, strict=True))
    if expected.keys() != rows.keys():
        raise ValueError("native intake response missing counters")
    for seq, item in expected.items():
        item.replay = rows[seq]


def mode(items):
    tags = set().union(*(item.modes for item in items))
    if len(tags) > 1 or tags == {"two"}:
        return "conflict"
    return next(iter(tags)) if tags else "unknown"


def groups(items):
    result = defaultdict(list)
    for item in items:
        if "replay" in item.shape:
            # Never deduplicate records with unknown action encoding by layout alone.
            result[item.trajectory or item.seq].append(item)
    return result.values()


def select(rows):
    return max(rows, key=lambda item: (item.replay.get("grade", 0), bool(item.expert_buckets),
                                       item.replay.get("plies", 0), item.format == "jgs"))


def teacher(rows):
    best = select(rows)
    if (mode(rows) != "dark" or best.replay.get("grade") != 2 or best.format != "jgs" or
            not best.expert_buckets):
        return None
    return best


def qo_evidence(qq_rows):
    counters = Counter()
    draw_tails = Counter()
    by_mode = defaultdict(Counter)
    for rows in qq_rows:
        if not rows:
            continue
        item = select(rows)
        audit = item.replay
        if not audit.get("grade"):
            continue
        label = mode(rows)
        fields = Counter(games=1, reveal_events=audit["reveals"], quiet_after_70=audit["quiet_after_70"],
                         contact_after_70=audit["contact_after_70"])
        fields[{1: "reveal_only", 0: "dark_only", -1: "reveal_unidentified"}[audit["profile"]]] += 1
        if audit["draw_tail"] >= 0:
            draw_tails[audit["draw_tail"]] += 1
            fields["draw_records"] += 1
            fields["draw_at_71"] += audit["draw_tail"] == 71
        counters.update(fields)
        by_mode[label].update(fields)
    return dict(counts=counters, by_mode=by_mode, draw_tails=draw_tails)


def teacher_summary(selected):
    bucket_sizes, families, support = Counter(), {}, defaultdict(set)
    games = []
    for i, (item, equivalents) in enumerate(selected, 1):
        family = families.setdefault(item.family, len(families)+1)
        bucket = min(item.expert_buckets)
        bucket_sizes[bucket] += 1
        all_sources = set().union(*(copy.buckets for copy in equivalents))
        support[family].update(all_sources)
        games.append(dict(game=i, family=family, source=bucket, sources=sorted(all_sources),
                          result=item.replay["result"], first=item.replay["first"],
                          ccw=item.replay["ccw"], reveal_profile=item.replay["profile"],
                          plies=item.replay["plies"], tape=item.wire.split()[2]))
    leave_out = {
        bucket: dict(validation=count,
                     training=sum(bucket not in support[row["family"]] for row in games),
                     distinct_validation_families=len({row["family"] for row in games if row["source"] == bucket}))
        for bucket, count in sorted(bucket_sizes.items())
    }
    return games, dict(games=len(games), families=len(families), by_source=bucket_sizes,
                       actionable_plies=sum(row["plies"] for row in games), leave_one_source=leave_out)


def summarize(items, counts, accounts):
    unique = list(groups(items))
    by_format = defaultdict(Counter)
    modes = Counter()
    for item in items:
        stats = by_format[item.format]
        stats[item.shape] += 1
        if "replay" in item.shape:
            stats["CBA"[item.replay.get("grade", 0)]] += 1
            stats["verified_plies"] += item.replay.get("plies", 0)
            stats[f"mode_{mode([item])}"] += 1
            stats[f"field_{item.mode_field}"] += 1
        elif item.shape == "single_layout":
            stats["native_valid_layout"] += item.replay.get("grade", 0)
    for rows in unique:
        modes[mode(rows)] += 1
    c3 = {item.c3_key for item in items if item.bare_qq and item.replay.get("c3grade")}
    selected = [(item, rows) for rows in unique if (item := teacher(rows)) is not None]
    games, teacher_counts = teacher_summary(selected)
    qq_rows = [[item for item in rows if item.format == "jgs"] for rows in unique]
    stats = dict(format_census=counts, container_accounting=accounts, unique_format=by_format,
                 semantic_games=len(unique), modes=modes, teacher=teacher_counts,
                 family_counts={name: len({item.family for item in items if item.format == name and item.family})
                                for name in {item.format for item in items}},
                 unique_native_layouts=len({item.layout for item in items if item.layout is not None
                                            and item.replay["grade"]}),
                 qq_rule_evidence=qo_evidence(qq_rows), new_games=0,
                 c3=dict(reconstructed_bare_accepted_keys=len(c3), teacher_content_overlap=sum(
                     item.c3_key in c3 for item, _ in selected)))
    return games, stats


def archive_bytes(games):
    data = "".join(json.dumps(game, sort_keys=True, separators=(",", ":"))+"\n" for game in games)
    return gzip.compress(data.encode("ascii"), compresslevel=6, mtime=0)


def run():
    started = perf_counter()
    items, counts, accounts = catalog()
    native_replay(items)
    games, stats = summarize(items, counts, accounts)
    if OUTPUT.resolve() != OUTPUT:
        raise ValueError("derived directory is redirected")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    compressed = archive_bytes(games)
    write_bytes(OUTPUT, "teacher.jsonl.gz", compressed)
    stats.update(seal=sha256(compressed).hexdigest(), bytes=len(compressed),
                 seconds=perf_counter()-started, peak_working_set_bytes=peak_memory())
    write_bytes(OUTPUT, "h1-aggregate.json", (json.dumps(stats, sort_keys=True)+"\n").encode("ascii"))
    return stats


if __name__ == "__main__":
    try:
        print(json.dumps(run(), sort_keys=True))
    except Exception as error:
        # Filesystem exceptions may contain a source name. Keep only the type.
        raise SystemExit(f"intake failed ({type(error).__name__})") from None

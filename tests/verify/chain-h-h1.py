"""Verify replay census, privacy, stream integrity and frozen controls."""

from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from audit_qq_archive import SEAT_BLOCKS, decode
from chain_h_formats import FORMATS
from chain_h_intake import OUTPUT, run
from frozen_gates import frozen_gates


GAME_FIELDS = {"game", "family", "source", "sources", "result", "first", "ccw", "reveal_profile", "plies", "tape"}


def private_tape(game):
    if set(game) != GAME_FIELDS:
        return False
    if not all(type(game[key]) is int for key in GAME_FIELDS - {"sources", "tape"}):
        return False
    if not all(type(source) is int and source > 0 for source in game["sources"]):
        return False
    raw = bytes.fromhex(game["tape"])
    public_offsets = {*range(10), 26, 27}
    for block in SEAT_BLOCKS:
        public_offsets.update({block-28, *range(block, block+30)})
    if any(raw[i] for i in range(412) if i not in public_offsets):
        return False
    _, _, _, events = decode(raw)
    return (len(raw) == 412+10*len(events) and game["result"] in (1, 2, 3) and
            sum(row[0] == 95 for row in events) == game["plies"] and
            all(row[0] == 95 or (row[0] == 245 and not any(row[5:])) for row in events))


def check_data(stats):
    raw = (OUTPUT / "teacher.jsonl.gz").read_bytes()
    games = list(map(json.loads, gzip.decompress(raw).splitlines()))
    teacher = stats["teacher"]
    c3 = stats["c3"]
    census = stats["format_census"]
    source_counts = Counter(str(game["source"]) for game in games)
    gates = {
        "source_census": census.keys() == FORMATS and all(row["files"] for row in census.values()),
        "teacher_schema": all(map(private_tape, games)) and len({g["game"] for g in games}) == len(games),
        "teacher_accounting": len(games) == teacher["games"] > 0 and source_counts == teacher["by_source"] and
                              len({g["family"] for g in games}) == teacher["families"] and
                              sum(g["plies"] for g in games) == teacher["actionable_plies"],
        "teacher_digest": sha256(raw).hexdigest() == stats["seal"] and len(raw) == stats["bytes"],
        "c3_reconstruction": c3["reconstructed_bare_accepted_keys"] == 3319 and
                             c3["teacher_content_overlap"] <= len(games),
        "native_replay": stats["unique_format"]["jgs"]["A"] >= len(games) and
                         stats["unique_format"]["jqh"]["B"] > 0,
        "source_holdout": any(group["validation"] > 0 and group["training"] > 0
                              for group in teacher["leave_one_source"].values()),
        "action_decode_coverage": not (stats["unique_format"].get("jqg", {}).get("opaque_10_byte_alignment") or
                                       stats["unique_format"].get("jqr", {}).get("C")),
    }
    return gates


def main():
    start = perf_counter()
    previous = OUTPUT / "teacher.jsonl.gz"
    old = sha256(previous.read_bytes()).hexdigest() if previous.is_file() else None
    sealed = {p: p.read_bytes() for p in (previous, OUTPUT / "h1-aggregate.json") if p.is_file()}
    run()
    stats = json.loads((OUTPUT / "h1-aggregate.json").read_bytes())
    if old is not None and old != stats["seal"]:  # never let a drifted re-intake replace sealed derived data
        for path, data in sealed.items():
            path.write_bytes(data)
    gates = check_data(stats)
    gates["deterministic_reingest"] = old is None or old == stats["seal"]
    frozen = frozen_gates()
    gates.update({name: value["pass"] for name, value in frozen.items()})
    gates["frozen_count"] = len(frozen) == 11
    print(json.dumps(dict(gates=gates, teacher=stats["teacher"], c3=stats["c3"],
                          teacher_sha256=stats["seal"], seconds=perf_counter()-start), sort_keys=True))
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        raise SystemExit(f"verification failed ({type(error).__name__})") from None

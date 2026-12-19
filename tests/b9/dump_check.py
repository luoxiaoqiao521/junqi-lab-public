"""B9 dump checks (tests/b9/DUMP_SPEC.md). Prints one JSON line.

  dump_check.py regress <prefix> <reference.json>   all five outputs byte-identical to the reference dump (exit 1 if not)
  dump_check.py card <prefix> <card.jsonl> <group> <first> <end>   write <prefix>.json (as tests/b7/fie/export.py)
"""
import json
import sys
from hashlib import file_digest
from pathlib import Path

EXTS = ["x", "keys", "events", "y", "geo"]


def sha(path):
    with Path(path).open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def main():
    mode, prefix = sys.argv[1], Path(sys.argv[2])
    hashes = {e: sha(prefix.with_suffix("." + e)) for e in EXTS}
    if mode == "regress":
        ref = json.loads(Path(sys.argv[3]).read_text())["hashes"]
        diff = [e for e in EXTS if hashes[e] != ref[e]]
        print(json.dumps(dict(check="h6 regression", identical=not diff, differing=diff)))
        sys.exit(1 if diff else 0)
    card = json.loads(Path(sys.argv[3]).read_text().strip().splitlines()[-1])
    group, first, end = sys.argv[4], int(sys.argv[5]), int(sys.argv[6])
    assert card["games"] + card.get("skipped", 0) == end - first and card["games_missing_third"] == 0 and min(card["thirds"]) > 0
    players = prefix.with_suffix(".players")
    assert players.stat().st_size == 4 * card["games"]
    card.update(first=first, end=end, group=group, hashes={**hashes, "players": sha(players)})
    with prefix.with_suffix(".json").open("x") as f:
        json.dump(card, f, indent=1)
    print(json.dumps(dict(check="card", prefix=str(prefix), roots=card["roots"], pieces=card["pieces"], hv3=card["hv3"])))


if __name__ == "__main__":
    main()

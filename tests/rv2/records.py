"""Read the two frozen QQ-format populations into private, sanitized stdin."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

if not sys.flags.isolated:
    raise RuntimeError("record intake requires python -I")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from audit_human_timing import sanitized_tape
from audit_qq_archive import decode, public_records
from chain_h_formats import qq_game
import chain_h_sources
from serial_replay_intake import hashes

ARCHIVE = ROOT / "build/ext/teaonly/jgs.tgz"
PIN = "78110a6d14bdd0d7b084b898bf6927d3ca37203316f4311b900f8ce19e1cca9e"


def external():
    if sha256(ARCHIVE.read_bytes()).hexdigest() != PIN:
        raise ValueError("archive digest mismatch")
    games = {}
    for raw in public_records(ARCHIVE):
        try:
            key, _, _, events = decode(raw)
        except ValueError as error:
            if str(error) != "four_complete_layouts":
                raise
            continue
        if key not in games:
            games[key] = sanitized_tape(raw, events)
    return games


def local():
    # Read H1's QQ sources in place, including ZIP/RAR members. No asset copy.
    common = subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                     cwd=ROOT, text=True).strip()
    accounting, seen, games = Counter(), set(), {}
    for index, path in enumerate(chain_h_sources.ROOTS):
        root = Path(common).parent / path.relative_to(ROOT)
        if not root.is_dir() or chain_h_sources.linked(root):
            continue
        for item in chain_h_sources.walk_root(root, index, {}, accounting):
            raw = item.raw
            if not raw.startswith(b"QQGame JQS"):
                continue
            digest = sha256(raw).digest()
            if digest in seen:
                continue
            seen.add(digest)
            try:
                record = qq_game(raw)
            except (ValueError, KeyError):
                continue
            trajectory = hashes(record.board, record.moves)[1]
            games.setdefault(trajectory, sanitized_tape(raw, record.events))
    return games

"""Whitelisted structural fields from locally archived Junqi formats."""

from collections import Counter
from dataclasses import dataclass
import re
from struct import unpack_from

from audit_qq_archive import decode, decode_rank_grid, grid, initial_board
from serial_replay_intake import QH_RANK, jqh


FORMATS = frozenset({".jgs", ".jqh", ".jqg", ".jqr", ".jql", ".jqm", ".jqs"})
QH_MAGIC = bytes.fromhex("474cea03ce07c602")
JQR_LAYOUTS = tuple(f"layout{i}".encode() for i in range(1, 5))
JQR_FIELDS = set(JQR_LAYOUTS) | {b"type", b"version", b"move", b"step", b"mode"}
JQR_FIELD = re.compile(rb'\["([A-Za-z][A-Za-z0-9_]*)"\]\s*=\s*(-?\d+|"(?:\\[\s\S]|[^"\\])*")')
ESCAPE = re.compile(rb"\\(\d{1,3}|.)", re.S)
LUA_ESCAPE = dict(zip(b"abfnrtv", b"\a\b\f\n\r\t\v", strict=True))
JQR_STOCK = Counter({0: 5, 31: 1, 32: 3, 33: 3, 34: 3, 35: 2, 36: 2,
                     37: 2, 38: 2, 39: 1, 40: 1, 41: 3, 42: 2})
CAMPS = (6, 8, 12, 16, 18)


@dataclass
class Record:
    kind: str
    shape: str
    layouts: tuple = ()
    board: dict | None = None
    moves: list | None = None
    events: list | None = None
    mode_field: str = "absent"
    content_key: str | None = None


def rank_to_native(rank):
    return rank - 2 if rank < 5 else 16 - rank


def qq_game(raw):
    key, layouts, _, events = decode(raw)
    if any(event[0] not in (95, 245) for event in events):
        raise ValueError("event_type")
    board = {point: rank_to_native(rank) for point, (_, rank) in initial_board(layouts).items()}
    moves = [(event[2], 16-event[3], event[4], 16-event[5]) for event in events if event[0] == 95]
    if not moves or not all(0 <= point <= 16 for move in moves for point in move):
        raise ValueError("coordinate")
    return Record("jgs", "four_seat_replay", tuple(layouts), board, moves, events, content_key=key)


def qh_game(raw):
    board, events = jqh(raw)
    moves = [row for row in events if row[0] <= 16]
    if not moves or not all(0 <= coordinate <= 16 for move in moves for coordinate in move):
        raise ValueError("coordinate")
    return Record("jqh", "four_seat_replay", board=board, moves=moves, events=events)


def lua_string(value):
    def substitute(match):
        code = match[1]
        if code.isdigit():
            return bytes([int(code)])
        return bytes([LUA_ESCAPE.get(code[0], code[0])])
    return ESCAPE.sub(substitute, value[1:-1])


def qr_game(raw):
    fields = {}
    for key, value in JQR_FIELD.findall(raw):
        if key not in JQR_FIELDS:
            continue
        if key in fields:
            raise ValueError("duplicate_structural_field")
        fields[key] = lua_string(value) if value.startswith(b'"') else int(value)
    if fields.get(b"type") != 1 or fields.get(b"version") != 1:
        raise ValueError("table_version")
    layouts = tuple(fields.get(key) for key in JQR_LAYOUTS)
    if not all(isinstance(row, bytes) and Counter(row) == JQR_STOCK and
               all(row[i] == 0 for i in CAMPS) for row in layouts):
        raise ValueError("table_layout")
    step, moves = fields.get(b"step"), fields.get(b"move")
    if type(step) is not int or not 0 < step <= 4096 or not isinstance(moves, bytes) or not moves:
        raise ValueError("table_actions")
    mode = "unmapped_enum" if isinstance(fields.get(b"mode"), int) else "absent"
    return Record("jqr", "four_seat_replay_partial", layouts, mode_field=mode)


def qs_layout(raw):
    values = unpack_from("<289i", raw, 108)
    pieces = {(i % 17, i // 17): QH_RANK[value] for i, value in enumerate(values) if value}
    for seat in range(4):
        points = [grid(seat, r, c) for r in range(6) for c in range(5) if (5*r+c) not in CAMPS]
        if pieces.keys() == set(points):
            native = bytes(pieces[point] for point in points)
            return Record("jqs", "single_layout", (native,))
    raise ValueError("snapshot_layout")


def classify(raw, extension, has_snapshot=False):
    if raw.startswith(b"QQGame JQS"):
        return qq_game(raw)
    if raw.startswith(QH_MAGIC):
        return qh_game(raw)
    if raw.startswith(b"QQGame JQL"):
        layout = decode_rank_grid(raw)
        if layout is None:
            raise ValueError("qq_layout")
        return Record("jql", "single_layout", (bytes(map(rank_to_native, (x for x in layout if x))),))
    if b'["layout1"]' in raw and b'["move"]' in raw:
        return qr_game(raw)
    if extension == ".jqs" and len(raw) == 1264:
        return qs_layout(raw)
    if extension == ".jqm" and len(raw) == 100 and has_snapshot:
        return Record("jqm", "snapshot_companion_unmapped")
    if extension == ".jqg" and raw and len(raw) % 10 == 0:
        return Record("jqg", "opaque_10_byte_alignment")
    raise ValueError("unknown_structure")

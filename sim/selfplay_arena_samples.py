"""Read one JQARENA1 file. Each feature row belongs to its acting seat only."""

from pathlib import Path
from struct import Struct

HEADER = Struct("<8sQQQIB")
ROW = Struct("<BBI129sHH")
ACTION = Struct("<BBiii")


def read_samples(path):
    """Return metadata and decision records. Use team_score only as a target."""
    with Path(path).open("rb") as stream:
        return decode_samples(stream)


def unpack(stream, layout):
    data = stream.read(layout.size)
    if len(data) != layout.size:
        raise ValueError("incomplete arena sample file")
    return layout.unpack(data)


def decode_row(stream, ply, result):
    seat, flags, quiet, board, count, selected = unpack(stream, ROW)
    if seat > 3 or flags > 15 or not 0 <= selected < count <= 129 * 128:
        raise ValueError("invalid arena observation or action count")
    cells = []
    for cell in board:
        owner, rank = (-1, -1) if not cell else divmod(cell - 1, 13)
        if cell:
            rank -= 1
        if owner > 3 or (owner >= 0 and owner != seat and rank != -1
                         and (rank != 0 or not (flags & (1 << owner)))):
            raise ValueError("invalid arena cell visibility")
        if owner == seat and rank == -1:
            raise ValueError("arena actor rank missing")
        cells.append((owner, rank))
    actions = tuple(unpack(stream, ACTION) for _ in range(count))
    if any(src >= 129 or dst >= 129 or src == dst for src, dst, *_ in actions):
        raise ValueError("invalid arena action coordinates")
    team_score = None if result == 4 else 0.5 if result == 3 else float(result - 1 == seat % 2)
    return dict(ply=ply, seat=seat, quiet_clock=quiet, revealed_flags=flags,
                cells=tuple(cells), actions=actions, selected=selected, team_score=team_score)


def decode_samples(stream):
    magic, rules, observation, prior, plies, result = unpack(stream, HEADER)
    if magic != b"JQARENA1" or result not in (1, 2, 3, 4):
        raise ValueError("invalid arena sample header")
    metadata = dict(version=1, rules_hash=rules, observation_hash=observation,
                    prior_hash=prior, result=result, plies=plies)
    rows = [decode_row(stream, ply, result) for ply in range(plies)]
    if stream.read(1):
        raise ValueError("trailing data in arena sample file")
    return metadata, rows

"""Shared loaders for the P6/P4 offline probes (analysis only; referee-side tables)."""
import json
from pathlib import Path
import numpy as np

OUT = Path("D:/junqi-lab/build/an")
LIB = Path("D:/junqi-lab/data/derived/layout-lib/layouts.txt")
FLAG, MINE, BOMB, ENG, PLT, COY, BN, RGT, BDE, DIV, CORPS, MARSHAL = range(12)


def library():
    rows = np.loadtxt(LIB, dtype=np.int8)
    assert rows.shape == (1615, 25)
    return rows


def deals(name):
    lines = (OUT / f"{name}_deals.jsonl").read_text().splitlines()
    head = json.loads(lines[0])
    games = [json.loads(x) for x in lines[1:]]
    return head, games


def geometry(head):
    s = np.array(head["slots"])  # r (0 front .. 5 back), c, kind (2 = HQ)
    return s[:, 0], s[:, 1], s[:, 2]


def mirror_perm(head):
    r, c, _ = geometry(head)
    pos = {(a, b): k for k, (a, b) in enumerate(zip(r, c))}
    return np.array([pos[(a, 4 - b)] for a, b in zip(r, c)])


def features(rows, head):
    """Per-layout features. Rows: (n, 25) ranks by slot."""
    r, c, kind = geometry(head)
    hq = np.flatnonzero(kind == 2)
    assert len(hq) == 2
    n = len(rows)
    big = rows >= DIV
    f = {}
    flag_slot = np.array([hq[0] if x[hq[0]] == FLAG else hq[1] for x in rows])
    assert all(rows[i, flag_slot[i]] == FLAG for i in range(n))
    other = np.where(flag_slot == hq[0], hq[1], hq[0])
    oth = rows[np.arange(n), other]
    f["R1"] = np.isin(oth, [PLT, COY, MINE])
    # Orthogonal board neighbours of each HQ: same back row +-1 column, and the slot in front.
    def nb(h):
        return [k for k in range(25) if (r[k] == r[h] and abs(c[k] - c[h]) == 1) or (c[k] == c[h] and r[k] == r[h] - 1)]
    nbr = {h: nb(h) for h in hq}
    f["mines_by_flag"] = np.array([(rows[i, nbr[flag_slot[i]]] == MINE).sum() for i in range(n)])
    f["R2"] = f["mines_by_flag"] >= 1
    back = r == 5
    f["R3"] = ~(big[:, back]).any(1)
    f["R4"] = ~(rows[:, back] == BOMB).any(1)
    front2 = r <= 1
    f["eng_front2"] = (rows[:, front2] == ENG).sum(1)
    f["R5"] = f["eng_front2"] >= 1
    f["R1_4"] = f["R1"] & f["R2"] & f["R3"] & f["R4"]
    f["big_front2"] = big[:, front2].sum(1)          # Div/Corps/Marshal in rows 0-1
    f["big_front3"] = big[:, r <= 2].sum(1)
    f["big_mean_row"] = np.array([r[np.flatnonzero(x >= DIV)].mean() for x in rows])
    f["marshal_row"] = np.array([r[np.flatnonzero(x == MARSHAL)[0]] for x in rows])
    f["flag_left"] = c[flag_slot] < 2
    f["bombs_front3"] = (rows[:, r <= 2] == BOMB).sum(1)
    f["mines_back2"] = (rows[:, r >= 4] == MINE).sum(1)
    f["mines_front_rows"] = (rows[:, r <= 3] == MINE).sum(1)
    f["eng_total_front3"] = (rows[:, r <= 2] == ENG).sum(1)
    return f

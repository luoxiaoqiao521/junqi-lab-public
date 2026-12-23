"""Export the user's layouts to DeepJunqi's human-layout JSON (agent.HumanLayoutPolicy / eval_dj --layouts).

usage: python tools/layouts_dj.py      (run with build/venv-rocm python; PYTHONPATH D:/junqi-dj/src;D:/junqi-dj/build)
Sources (our 25-slot seat layouts, ranks Flag0 Mine1 Bomb2 Engineer3 ... Marshal11):
  data/derived/c3-human-layout-prior/book.bin   11,012 complete layouts from the human game records (25 bytes each)
  data/derived/layout-lib/layouts.txt           1,615 unique layouts from 'Layout library/'
Mapping (tests/p0b/bridge.py, verified by edge sets): our slot k = k-th non-camp cell of rows 0-5 x cols 0-4 of
seat 0 (node 5r+c) -> DJ node 30*2 + 5r + (4-c) (our S = DJ seat 2); ranks by name. Each layout is checked with DJ's
deployment_mask (flag in HQ, mines in the back rows, no bomb in the front row); failures are counted, not kept.
Outputs in data/derived/layouts-dj/: human-train.json and human-eval.json (90/10 split by a hash of the layout, so
evaluation layouts are never trained on) and library.json. Prints counts only, never layout contents.
"""
import hashlib
import json
from pathlib import Path

import numpy as np

import junqi_four_dark as jf
from junqi.agent import HUMAN_LAYOUT_FORMAT, RULESET, deployment_mask

ROOT = Path("D:/junqi-lab")
OUT = ROOT / "data/derived/layouts-dj"
RANK = {0: 11, 1: 9, 2: 10, 3: 0, 4: 1, 5: 2, 6: 3, 7: 4, 8: 5, 9: 6, 10: 7, 11: 8}
CAMP = {(1, 1), (1, 3), (3, 1), (3, 3), (2, 2)}
SLOTS = [(r, c) for r in range(6) for c in range(5) if (r, c) not in CAMP]


def converter():
    cells = [int(x) for x in jf.board()["deployment_cells"][2]]
    pos = {cell: i for i, cell in enumerate(cells)}
    perm = [pos[60 + 5 * r + (4 - c)] for r, c in SLOTS]  # our slot k -> index in DJ seat-2 layout
    if sorted(perm) != list(range(25)):
        raise RuntimeError("slot mapping is not a permutation of DJ deployment cells")

    def convert(row):
        out = [0] * 25
        for k, rank in enumerate(row):
            out[perm[k]] = RANK[int(rank)]
        return out
    return convert


def valid(layout):
    try:
        deployment_mask(0, np.asarray(layout, dtype=np.uint8).tobytes())
        return True
    except Exception:
        return False


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    convert = converter()
    book = (ROOT / "data/derived/c3-human-layout-prior/book.bin").read_bytes()
    human = [list(book[i:i + 25]) for i in range(0, len(book), 25)]
    library = [list(map(int, l.split())) for l in open(ROOT / "data/derived/layout-lib/layouts.txt", encoding="utf-8")]
    report = {}
    pools = {}
    for name, rows in (("human", human), ("library", library)):
        conv = [convert(r) for r in rows]
        ok = [l for l in conv if valid(l)]
        uniq = list({bytes(l): l for l in ok}.values())
        report[name] = dict(source=len(rows), valid=len(ok), unique=len(uniq))
        pools[name] = uniq
    train = [l for l in pools["human"] if hashlib.sha256(bytes(l)).digest()[0] >= 26]  # about 90%
    held = [l for l in pools["human"] if hashlib.sha256(bytes(l)).digest()[0] < 26]
    for fname, rows in (("human-train.json", train), ("human-eval.json", held), ("library.json", pools["library"])):
        (OUT / fname).write_text(json.dumps(dict(format=HUMAN_LAYOUT_FORMAT, ruleset=RULESET, layouts=rows)), encoding="utf-8")
        report[fname] = len(rows)
    (OUT / "manifest.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()

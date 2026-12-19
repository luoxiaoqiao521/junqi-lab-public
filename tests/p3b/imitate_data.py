"""P3B-0C data: HV11 league games (data/derived/fw1/lc1, current champion only) replayed in the DeepJunqi referee,
recording at every ply the mover's DeepJunqi model view (canonical, mover-relative), its legal model actions, the
HV11 move's index among them, and the final outcome from the mover's side. Used for imitation cold start.

Only all-random-library games (mode 0, no fixed layout ids): their layouts are exactly the deal reproduced by
`p0b1.exe serve` ("game <split> <index>"), and B9 showed repeated chooser layouts invite memorisation.
Truncated games are skipped. A game whose move is not legal in the DJ referee is cut at that ply (counted).

  imitate_data.py <first> <end> <out.npz>      (lc1 indices [first, end); prints one JSON line)
Run with build/venv-train python from the repo root.
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "D:/junqi-lab/tests/p0b")
from bridge import Ours, dj_game, to_dj, jf  # noqa: E402  (bridge sets the DeepJunqi import path)
from junqi.agent import four_dark_policy_inputs  # noqa: E402

H = 64
EXE = "D:/junqi-lab/build/fw1/p0b1.exe"
KEYS = ["cells", "history", "global", "piece_support", "capture_counts", "remaining_inventory"]


def header(path):
    with open(path, "rb") as f:
        b = f.read()
    h = struct.unpack("15i", b[:60])
    body = b[60 + 4 * h[14]:]
    moves = np.frombuffer(body, np.uint8).reshape(-1, 2)
    return h, moves


def main():
    first, end, out = int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
    assert not out.exists()
    ours = Ours(EXE)
    cols = {k: [] for k in KEYS}
    legal, offsets, label, outcome, game_id, ply_no = [], [0], [], [], [], []
    stats = dict(games=0, skipped_layout=0, skipped_truncated=0, missing=0, cut=0, positions=0)
    for idx in range(first, end):
        path = Path(f"data/derived/fw1/lc1/g-{idx}.bin")
        if not path.exists():
            stats["missing"] += 1
            continue
        h, moves = header(path)
        if h[5] != 0 or any(i >= 0 for i in h[6:10]):
            stats["skipped_layout"] += 1
            continue
        result = h[4]  # ours: 1 team0 (S,N) wins, 2 team1 wins, 3 draw, 4 truncated
        if result == 4:
            stats["skipped_truncated"] += 1
            continue
        r = ours.ask(f"game {h[2]} {idx}")
        g = dj_game([int(x) for x in r[2:]], int(r[1]), 1)
        stats["games"] += 1
        for t, (f, to) in enumerate(moves):
            turn = int(g.turn)
            view, acts, _ = four_dark_policy_inputs(g, H)
            target = jf.transform_action(jf.action_id(to_dj(int(f)), to_dj(int(to))), (4 - turn) % 4)
            k = np.flatnonzero(np.asarray(acts) == target)
            if len(k) != 1:
                stats["cut"] += 1
                break
            for key in KEYS:
                cols[key].append(np.asarray(view[key]))
            legal.append(np.asarray(acts, np.int16))
            offsets.append(offsets[-1] + len(acts))
            label.append(int(k[0]))
            team = turn % 2  # DJ team 0 = DJ seats 0, 2 = our N, S = our team 0
            outcome.append(1 if result == 3 else (2 if (result == 1) == (team == 0) else 0))  # loss/draw/win
            game_id.append(idx)
            ply_no.append(t)
            g.step(jf.action_id(to_dj(int(f)), to_dj(int(to))))
        if not g.done and stats["cut"] == 0:
            pass
    ours.close()
    stats["positions"] = len(label)
    np.savez(out, **{k: np.stack(v) for k, v in cols.items()}, legal=np.concatenate(legal), offsets=np.asarray(offsets, np.int64),
             label=np.asarray(label, np.int16), outcome=np.asarray(outcome, np.int8), game=np.asarray(game_id, np.int32),
             ply=np.asarray(ply_no, np.int16))
    print(json.dumps(dict(stage="P3B-0C data", first=first, end=end, out=str(out), **stats)), flush=True)


if __name__ == "__main__":
    main()

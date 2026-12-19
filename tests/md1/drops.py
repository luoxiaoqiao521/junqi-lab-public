"""MD1: per-game decisive-drop list from LR1's trajectories, for the arena `drops` stage. Zero new games.

  drops.py <j1.f32> <c1w.model> <cache_dir> <out.txt>

Same rows, C1w r, in-sample 3-param fit and 8-row trailing-mean drop as tests/lr1/analyze.py (functions imported,
the drop loop mirrored with the game index kept). Checks the phase histogram against LR1's (1093/1376/565/36).
Writes local lines "index loser_team drop_ply plies control_start" (control_start = a random 13-ply window start in
the same game that does not overlap [drop-8, drop+4], -1 if none). Game ids and plies only; no layouts.
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location("lr1", Path(__file__).resolve().parents[1] / "lr1" / "analyze.py")
lr1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lr1)

BEFORE, AFTER = 8, 4          # window [drop-8, drop+4] = 13 plies
SEED = 20261218
LR1_HIST = {"<40": 1093, "40-99": 1376, "100-179": 565, "180+": 36}


def drops(us, p_c1w, w):
    game, ply, team = us[:, lr1.C_GAME].astype(np.int64), us[:, lr1.C_PLY2].astype(np.int64), us[:, lr1.C_TEAM].astype(int)
    p0 = np.where(team == 0, p_c1w, 1 - p_c1w)
    w0 = np.where(team == 0, w, 1 - w)
    order = np.lexsort((ply, game))
    game, ply, p0, w0 = game[order], ply[order], p0[order], w0[order]
    starts = np.r_[0, np.flatnonzero(np.diff(game)) + 1, len(game)]
    out, gaps = [], 0
    for s, e in zip(starts[:-1], starts[1:]):
        if e - s < 2 * lr1.WIN + 1:
            continue
        g_ply, res0 = ply[s:e], float(w0[s])
        gaps += int(np.any(np.diff(g_ply) != 1) or g_ply[0] != 0)
        if res0 == .5:
            continue
        sm = lr1.smooth(p0[s:e])
        loser = sm if res0 == 0 else 1 - sm
        d = loser[:-lr1.WIN] - loser[lr1.WIN:]
        j = int(np.argmax(d))
        out.append((int(game[s]), 0 if res0 == 0 else 1, int(g_ply[j + lr1.WIN]), int(g_ply[-1]) + 1))
    return out, gaps


def main(j1, model, cache_dir, dest):
    us, them, checks = lr1.load(j1)
    w = (us[:, lr1.C_RES].astype(np.float64) + 1) / 2
    r = lr1.c1w_r(us, them, model, Path(cache_dir) / "c1w_r.npy")
    one, hand = np.ones(len(w)), us[:, lr1.HAND].astype(np.float64) / 10
    _, p_c1w, _ = lr1.fit_cols(np.c_[one, hand, r], w, lr1.hv2fit.folds(us[:, lr1.C_GAME].astype(np.int64)))
    rows, gaps = drops(us, p_c1w, w)
    hist = lr1.hist_phase([x[2] for x in rows])
    print(json.dumps(dict(games=checks["games"], decisive=len(rows), hist=hist, non_consecutive_games=gaps)))
    assert len(rows) == 3070 and hist == LR1_HIST, "drop list does not reproduce LR1"
    rng = np.random.default_rng(SEED)
    lines = []
    for g, loser, dp, plies in rows:
        lo, hi = dp - BEFORE, dp + AFTER
        ok = [b for b in range(0, plies - (BEFORE + AFTER)) if b + BEFORE + AFTER < lo or b > hi]
        lines.append(f"{g} {loser} {dp} {plies} {int(rng.choice(ok)) if ok else -1}")
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    Path(dest).write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])

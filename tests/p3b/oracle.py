"""Gap-map S2/S5 diagnostic: narrow the mover's piece_support for ENEMY pieces to their true kinds before the net reads
it. Judge-side only (red line 4 allows truth as a diagnostic); never used in play or for training data.

Modes: none | all | bomb | bomb40 | marshal | flag | all:LO-HI (plies) | bbomb | bbomb40
For a single kind (bomb, marshal, flag) the oracle reveals which enemy pieces are that kind AND that the others are not.
bbomb / bbomb40 ("belief oracle"): the same hint from DeepJunqi belief v4 instead of the truth, abstaining when unsure
(64 worlds from the mover's own information; bomb at p >= 0.85, not-a-bomb at p <= 0.05, otherwise untouched, with
per-seat count guards). An earlier version that declared "not a bomb" below p = 0.5 cleared the true bombs whenever
belief was diffuse and was withdrawn (2026-12-19). Its score against the truth arm sizes the belief lever.
"""
import numpy as np

from junqi import judge
import junqi_four_dark as jf

BOMB, MARSHAL, FLAG = 10, 8, 11
KIND = {"bomb": BOMB, "bomb40": BOMB, "marshal": MARSHAL, "flag": FLAG}
_ROT = np.asarray(jf.board()["rotations"])


def _single(x):
    return x != 0 and (int(x) & (int(x) - 1)) == 0


def _to_canonical(g, mover, absolute_values, canonical_support):
    """Map an absolute-frame per-cell array into the mover's canonical frame (direction 1), found by matching the
    mover's own support in both frames."""
    own_abs = np.asarray(judge.observe_for(g, mover, history_limit=1, canonical=False)["piece_support"])
    for rot in _ROT:
        if np.array_equal(own_abs[rot], canonical_support):
            return np.asarray(absolute_values)[rot]
        inv = np.argsort(rot)
        if np.array_equal(own_abs[inv], canonical_support):
            return np.asarray(absolute_values)[inv]
    raise RuntimeError("no rotation maps the absolute view onto the canonical view")


_BELIEF = {}


DECLARE, CLEAR, WORLDS = 0.85, 0.05, 64  # abstaining hint: say "bomb" or "not a bomb" only when belief is this sure


def _belief_truth(g, mover):
    """Absolute-frame bomb hint from DJ belief v4 (only the mover's own information is used). Abstains where unsure:
    bomb bit at p >= DECLARE, 'not a bomb' marker at p <= CLEAR, 0 (cell untouched) otherwise. Per enemy seat it never
    declares more bombs than that seat can still have, and never clears so many cells that its bombs have no room."""
    from junqi.search import BeliefSampler, information_state
    if "s" not in _BELIEF:
        _BELIEF["s"] = BeliefSampler.load("D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-belief-v4-best.pt", "cuda")
        _BELIEF["rng"] = np.random.default_rng(12345)
    state = information_state(g, 256)
    worlds = _BELIEF["s"](state, WORLDS, _BELIEF["rng"]).games
    if not worlds:
        return None
    boards = [judge.snapshot(w)["board"] for w in worlds]
    owners = boards[0][:, 0]
    p = np.mean([b[:, 1] == BOMB for b in boards], axis=0)
    hint = np.zeros(jf.CELLS, np.int64)
    for enemy in ((mover + 1) % 4, (mover + 3) % 4):
        cells = np.flatnonzero(owners == enemy)
        left = max(int((b[cells, 1] == BOMB).sum()) for b in boards)  # bombs this seat can still have
        possible = [c for c in cells if p[c] > 0]
        declare = [c for c in sorted(cells, key=lambda c: -p[c]) if p[c] >= DECLARE][:left]
        clear = [c for c in cells if p[c] <= CLEAR]
        if len([c for c in possible if c not in clear]) < left:
            clear = []  # clearing would leave this seat's bombs nowhere to be
        for c in clear:
            hint[c] = 1 << 0  # marker: not a bomb
        for c in declare:
            hint[c] = 1 << BOMB
    return hint


def narrow(view, g, mode, ply):
    if mode in ("", "none"):
        return view
    lo, hi = 0, 10 ** 9
    if mode.startswith("all:"):
        lo, hi = (int(x) for x in mode[4:].split("-"))
        mode = "all"
    if mode in ("bomb40", "bbomb40"):
        hi = 40
    belief = mode.startswith("bbomb")
    if belief:
        mode = "bomb"
    if not lo <= ply < hi:
        return view
    mover = int(g.turn)
    truth_abs = np.zeros(jf.CELLS, np.int64)
    if belief:
        pseudo = _belief_truth(g, mover)
        if pseudo is None:
            return view
        truth_abs = pseudo
    for enemy in (() if belief else ((mover + 1) % 4, (mover + 3) % 4)):
        sup = np.asarray(judge.observe_for(g, enemy, history_limit=1, canonical=False)["piece_support"])
        for c, x in enumerate(sup):
            if _single(x):
                truth_abs[c] = int(x)  # the enemy's own pieces (and public ones, which the mover knows anyway)
    support = np.asarray(view["piece_support"]).astype(np.int64)
    truth = _to_canonical(g, mover, truth_abs, support)
    out = support.copy()
    for c in range(len(out)):
        if not truth[c] or _single(out[c]) or (not belief and not (out[c] & truth[c])):
            continue  # empty, already known, or not an enemy piece the mover is unsure about
        if mode == "all":
            out[c] = truth[c]
        else:
            bit = 1 << KIND[mode]
            if belief and truth[c] == bit and not (out[c] & bit):
                continue  # belief's guess contradicts what the mover already knows: leave the cell as it is
            narrowed = bit if truth[c] == bit else (out[c] & ~bit)
            out[c] = narrowed if narrowed else out[c]
    view = dict(view)
    view["piece_support"] = out.astype(np.asarray(view["piece_support"]).dtype)
    return view

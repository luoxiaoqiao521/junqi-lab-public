"""Gap split for the bomb-information ceiling: which part of the +0.252 oracle gain is reachable by better inference,
and which part is irreducible. Diagnostic arms only (red line 4: the judge's truth is used to build test hints,
never in play and never as training input).

Proposed by junqi-lab-cf for review; design from a Gemini consult, checked against tests/p3b/oracle.py,
tests/p3b/eval_dj.py and DeepJunqi junqi.search / junqi.judge APIs.

Why not tests/p3b/oracle.py "bbomb": it declares a piece a bomb when >= 8 of 16 belief worlds agree and otherwise marks
it NOT a bomb. With a diffuse posterior (about 2 bombs among 10+ candidates per seat) every bomb bit is cleared,
the true bombs included. That measures a false-certainty penalty, not belief quality. The arms below never assert
anything that is not either true or above a confidence threshold, and they abstain otherwise.

Arms (mode strings for narrow_ext):
  erasure:P          reveal the TRUE bomb / not-bomb status of each unresolved enemy piece with probability P,
                     persistent per piece. P=0 equals plain HV14 and P=1 equals the "bomb" oracle. The curve
                     score(P) maps delivered bits to Elo with zero false information.
  noisy:FN:FP        persistent wrong hints: a true bomb is marked safe with prob FN, a non-bomb marked bomb with
                     prob FP. Diagnostic for how costly each kind of belief error is to a policy never trained on hints.
  abstain:HI:LO:N    belief v4 with N worlds: declare bomb where p >= HI, clear where p <= LO, abstain otherwise;
                     seat guards never declare more than the remaining bombs or clear below them.
  v4conf:HI:LO:N     TRUE status, but only on pieces where v4 is confident (p >= HI or p <= LO).
  v4unc:HI:LO:N      TRUE status, but only where v4 abstains. v4conf + v4unc partition the "bomb" oracle:
                     v4conf - abstain = the cost of v4's errors where it is confident;
                     v4unc = the oracle value outside v4's current certainty (better inference + irreducible).
  unmoved            TRUE status only on enemy pieces that have never moved (rough irreducible core early on).
  psamp              narrow to one world sampled from v4 (Thompson-style stress test; a lower bound, not an estimate).

Integration (eval_dj.play): create Tracker(g) after game_from_layouts, call tracker.update(g) after every g.step(),
and replace oracle.narrow(view, g, mode, plies) by narrow_ext(view, g, mode, plies, tracker, seed).
"""
import hashlib

import numpy as np

from junqi import judge

import oracle  # tests/p3b/oracle.py: _to_canonical, _single, BOMB

BOMB = oracle.BOMB
BIT = 1 << BOMB
BOMBS_PER_SEAT = 2
KEEP, DECLARE_BOMB, DECLARE_SAFE = 0, 1, 2

_BELIEF = {}


class Tracker:
    """Stable piece ids across moves (absolute frame): id = the piece's cell at ply 0. One piece moves per step, so
    a piece that arrives on a cell is the one that vacated a cell with the same owner and kind."""

    def __init__(self, g):
        b = judge.snapshot(g)["board"]
        self.prev = b.copy()
        self.ids = {int(c): int(c) for c in np.flatnonzero(b[:, 1] >= 0)}

    def update(self, g):
        b, p = judge.snapshot(g)["board"], self.prev
        vacated = [c for c in self.ids if b[c, 1] < 0]
        changed = [int(c) for c in np.flatnonzero(b[:, 1] >= 0) if p[c, 1] < 0 or tuple(p[c]) != tuple(b[c])]
        ids = {c: i for c, i in self.ids.items() if b[c, 1] >= 0 and c not in changed}
        for d in changed:
            src = next((s for s in vacated if tuple(p[s]) == tuple(b[d])), None)
            ids[d] = self.ids[src] if src is not None else d
        self.ids, self.prev = ids, b.copy()


def _u01(*keys):
    """Deterministic uniform [0, 1) from integer keys (persistent per game, team and piece)."""
    h = hashlib.blake2b(digest_size=8)
    for k in keys:
        h.update(int(k).to_bytes(8, "little", signed=True))
    return (int.from_bytes(h.digest(), "little") >> 11) / float(1 << 53)


def _unresolved(mask):
    return bool(mask & BIT) and bool(mask & ~BIT)


def _belief_probs(g, n_worlds, uniform=False):
    """Per-cell (absolute frame) bomb frequency over n_worlds sampled from the mover's own information state:
    DeepJunqi belief v4, or rule-consistent sampling (search.sample_worlds) when uniform=True."""
    from junqi.search import BeliefSampler, information_state, sample_worlds
    if "s" not in _BELIEF:
        _BELIEF["s"] = BeliefSampler.load("D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-belief-v4-best.pt",
                                          "cuda")
        _BELIEF["rng"] = np.random.default_rng(12345)
    state = information_state(g, 256)
    worlds = (sample_worlds(state, n_worlds, _BELIEF["rng"]) if uniform
              else _BELIEF["s"](state, n_worlds, _BELIEF["rng"])).games
    if not worlds:
        return None
    bombs = np.zeros(len(judge.snapshot(g)["board"]))
    for w in worlds:
        bombs += judge.snapshot(w)["board"][:, 1] == BOMB
    return bombs / len(worlds)


def _seat_guarded(cells, probs, support, owners, seat, hi, lo):
    """Abstaining decisions for one enemy seat with count guards."""
    out = {}
    mine = [c for c in cells if owners[c] == seat]
    remaining = BOMBS_PER_SEAT - sum(1 for c in np.flatnonzero(owners == seat) if support[c] == BIT)
    ranked = sorted(mine, key=lambda c: -probs[c])
    declared = [c for c in ranked if probs[c] >= hi][:max(remaining, 0)]
    out.update({c: DECLARE_BOMB for c in declared})
    rest = [c for c in ranked if c not in out]
    protected = set(rest[:max(remaining - len(declared), 0)])
    out.update({c: DECLARE_SAFE for c in rest if c not in protected and probs[c] <= lo})
    return out


def decisions(g, mode, ply, tracker, seed):
    """Absolute-frame per-cell hint codes (KEEP / DECLARE_BOMB / DECLARE_SAFE) for the mover's enemy pieces."""
    mover = int(g.turn)
    team = mover % 2
    board = judge.snapshot(g)["board"]
    owners, kinds = board[:, 0], board[:, 1]
    moved = judge.snapshot(g)["moved"][::-1]  # bitset text: last square first
    support = np.asarray(judge.observe_for(g, mover, history_limit=1, canonical=False)["piece_support"]).astype(np.int64)
    enemies = ((mover + 1) % 4, (mover + 3) % 4)
    cells = [int(c) for c in np.flatnonzero(np.isin(owners, enemies)) if _unresolved(int(support[c]))]
    hint = np.zeros(len(board), np.int64)
    truth = {c: DECLARE_BOMB if kinds[c] == BOMB else DECLARE_SAFE for c in cells}
    name, *args = mode.split(":")
    if name == "erasure":
        p = float(args[0])
        for c in cells:
            if _u01(seed, team, tracker.ids.get(c, c), 101) < p:
                hint[c] = truth[c]
    elif name == "noisy":
        fn, fp = float(args[0]), float(args[1])
        for c in cells:
            flip = fn if truth[c] == DECLARE_BOMB else fp
            wrong = _u01(seed, team, tracker.ids.get(c, c), 203) < flip
            hint[c] = (DECLARE_SAFE if truth[c] == DECLARE_BOMB else DECLARE_BOMB) if wrong else truth[c]
    elif name == "unmoved":
        for c in cells:
            if moved[c] == "0":
                hint[c] = truth[c]
    elif name in ("abstain", "v4conf", "v4unc", "psamp"):
        if name == "psamp":
            probs = _belief_probs(g, 1)
            hi, lo = 0.5, 0.5
        else:
            hi, lo, n = float(args[0]), float(args[1]), int(args[2]) if len(args) > 2 else 64
            probs = _belief_probs(g, n)
        if probs is None:
            return hint
        for seat in enemies:
            guarded = _seat_guarded(cells, probs, support, owners, seat, hi, lo)
            for c in [c for c in cells if owners[c] == seat]:
                confident = c in guarded
                if name in ("abstain", "psamp") and confident:
                    hint[c] = guarded[c]
                elif name == "v4conf" and confident:
                    hint[c] = truth[c]
                elif name == "v4unc" and not confident:
                    hint[c] = truth[c]
    else:
        raise ValueError(f"unknown mode {mode}")
    return hint


def narrow_ext(view, g, mode, ply, tracker, seed):
    """Like oracle.narrow, for the arms above: apply hint codes to the mover's canonical piece_support."""
    if mode.split(":")[0] not in ("erasure", "noisy", "unmoved", "abstain", "v4conf", "v4unc", "psamp"):
        return oracle.narrow(view, g, mode, ply)
    mover = int(g.turn)
    support = np.asarray(view["piece_support"]).astype(np.int64)
    hint = oracle._to_canonical(g, mover, decisions(g, mode, ply, tracker, seed), support)
    out = support.copy()
    for c in np.flatnonzero(hint):
        if hint[c] == DECLARE_BOMB and out[c] & BIT:
            out[c] = BIT
        elif hint[c] == DECLARE_SAFE and out[c] & ~BIT:
            out[c] = out[c] & ~BIT
    view = dict(view)
    view["piece_support"] = out.astype(np.asarray(view["piece_support"]).dtype)
    return view

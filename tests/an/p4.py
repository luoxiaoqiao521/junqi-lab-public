"""P4: does whole-layout structure add information beyond the HV5 per-piece belief? (h5, split 1, games 2400-2799)

Library-particle posterior per hidden seat (two enemies and the partner; four-dark ally_visibility=none):
  particles = layouts of the split-0 pool plus their left-right mirrors (family-disjoint from split 1 by panel
  construction; the true h5 layout is never a particle, checked below), weighted
  w_L = exp(-lam * #slots whose public support mask excludes L[slot]) (soft: no library layout matches exactly),
  marginalised per slot, restricted to the public mask, smoothed with eta * uniform-over-mask.
Public masks = info[...,2] of the B7 raw dump (the same public support the champion sees; dump.cpp asserts the true
label is always inside). Labels are used only for scoring.
Arms vs HV5 (a01vote prediction.npy on the same live hidden pieces):
  mix: (1-a) p_hv5 + a q ;  poe: p_hv5 * (q_lam / q_0)^b normalised (q_0 = the same pool with lam=0).
Hyper-parameters chosen by 2-fold game cross-fit; out-of-fold gain with game-bootstrap CI.
Diagnostic only (leaky by construction): the split-1 pool, which contains the true layouts.
"""
import json
import sys
import numpy as np
from common import OUT, library, deals, mirror_perm

RAW = "D:/junqi-lab/build/b7/raw/h5"
CACHE = "D:/junqi-lab/build/b7/cache/fed6f7b67bdda1a3-b1a218ceec632cbb/h5"
PRED = "D:/junqi-lab/build/b7/runs/a01vote/prediction.npy"
DT = np.dtype([('info', '<i2', (100, 8)), ('live', '<f4', (75, 320))])
RNG = np.random.default_rng(20261218)
LAMS = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0]
ETAS = [0.02, 0.1, 0.3]
ALPHAS = np.round(np.arange(0, 0.61, 0.05), 2)
BETAS = np.round(np.arange(0, 1.01, 0.1), 2)


def load():
    keys = np.fromfile(RAW + ".keys", "<i4").reshape(-1, 5)
    y = np.fromfile(RAW + ".y", np.int8).reshape(-1, 75).astype(int)
    info = np.array(np.memmap(RAW + ".x", mode="r", dtype=DT)["info"])
    live = np.load(CACHE + "/live.npy")
    assert np.array_equal(live, (info[:, :75, 0] >= 0) & (info[:, :75, 4] < 0)), "live definition"
    pred = np.load(PRED).astype(np.float64)
    root, tok = np.nonzero(live)
    nll = -np.log(pred[np.arange(len(root)), y[root, tok]]).mean()
    assert abs(nll - 1.5699946849904738) < 1e-6, nll
    return keys, y, info, live, pred, root, tok


def pool_rows(head, rows, split, mirror=True):
    p = rows[np.array(head["pools"][split])]
    if mirror:
        p = np.unique(np.vstack([p, p[:, mirror_perm(head)]]), axis=0)
    return p


def family(rows, perm):
    """Same key as hv::family: lexicographic min of the layout and its left-right mirror."""
    return [min(tuple(r_), tuple(m_)) for r_, m_ in zip(rows.tolist(), rows[:, perm].tolist())]


def masks(info):
    bits = info[:, :75, 2].astype(np.int64) & 0xFFF
    M = ((bits[..., None] >> np.arange(12)) & 1).astype(np.float32)  # (roots, 75, 12)
    return M


def particle_marginals(M, P, lams, chunk=256):
    """M: (roots, 75, 12) masks; P: (N, 25) particles. Returns {lam: (roots, 75, 12)} marginals (unmasked)
    plus exact-consistency counts. Seats are the 3 blocks of 25 relative tokens."""
    N = len(P)
    O = np.zeros((N, 300), np.float32)
    O[np.repeat(np.arange(N), 25), (np.arange(25) * 12)[None, :].repeat(N, 0).ravel() + P.ravel()] = 1
    R = len(M)
    out = {l: np.zeros((R, 75, 12), np.float32) for l in lams}
    exact = np.zeros((R, 3), np.int32)
    for a in range(0, R, chunk):
        b = min(R, a + chunk)
        for s in range(3):
            m = M[a:b, 25 * s:25 * s + 25].reshape(b - a, 300)
            ok = m.reshape(b - a, 25, 12).sum(2) > 0  # inactive seat -> all-zero masks
            hits = m @ O.T  # (B, N)
            viol = 25 - hits
            exact[a:b, s] = (viol == 0).sum(1)
            for l in lams:
                w = np.exp(-l * (viol - viol.min(1, keepdims=True)))
                w /= w.sum(1, keepdims=True)
                q = (w @ O).reshape(b - a, 25, 12)
                q[~ok] = 1 / 12
                out[l][a:b, 25 * s:25 * s + 25] = q
    return out, exact


def finish(q, M, eta):
    """Restrict to the public mask, renormalise, smooth with eta * uniform over the mask."""
    qm = q * M
    s = qm.sum(-1, keepdims=True)
    u = M / M.sum(-1, keepdims=True).clip(min=1)
    qm = np.where(s > 0, qm / np.where(s > 0, s, 1), u)
    return (1 - eta) * qm + eta * u


def game_loss(root_g, loss, games):
    """Per-game summed loss and counts (for piece-weighted paired estimates)."""
    gi = np.searchsorted(games, root_g)
    return np.bincount(gi, loss, minlength=len(games)), np.bincount(gi, minlength=len(games))


def run(pool_name, P, keys, y, M, live, pred, root, tok, folds):
    games = np.unique(keys[:, 0])
    G = keys[root, 0]
    yt = y[root, tok]
    base = -np.log(pred[np.arange(len(root)), yt])
    marg, exact = particle_marginals(M, P, LAMS + [0.0])
    Ml = M[root, tok]
    enemy = tok // 25 != 1
    gsum, esum = {}, {}
    arms = gsum

    def rec(k, v):
        gsum[k] = game_loss(G, v, games)[0]
        esum[k] = game_loss(G[enemy], v[enemy], games)[0]

    q0 = {e: finish(marg[0.0], M, e)[root, tok] for e in ETAS}
    for l in LAMS:
        for e in ETAS:
            q = finish(marg[l], M, e)[root, tok]
            rec(("lib", l, e, 0), -np.log(q[np.arange(len(root)), yt]))
            pt, qt = pred[np.arange(len(root)), yt], q[np.arange(len(root)), yt]
            for a in ALPHAS[1:]:
                rec(("mix", l, e, a), -np.log((1 - a) * pt + a * qt))
            ratio = np.log(q) - np.log(q0[e])
            for bta in BETAS[1:]:
                lp = np.log(pred.clip(1e-30)) + bta * ratio
                lp = np.where(Ml > 0, lp, -np.inf)
                lp -= lp.max(1, keepdims=True)
                p = np.exp(lp); p /= p.sum(1, keepdims=True)
                rec(("poe", l, e, bta), -np.log(p[np.arange(len(root)), yt].clip(1e-300)))
    bsum, cnt = game_loss(G, base, games)
    besum, ecnt = game_loss(G[enemy], base[enemy], games)
    res = dict(pool=pool_name, particles=int(len(P)), hv5_nll=float(base.mean()),
               exact_consistent_share=float((exact > 0).mean()),
               exact_consistent_by_third=[float((exact[keys[:, 1] * 3 // keys[:, 3] == t] > 0).mean()) for t in range(3)])
    for kind in ("lib", "mix", "poe"):
        cands = [k for k in arms if k[0] == kind]
        # In-sample best (optimistic) and 2-fold cross-fit (honest).
        full = {k: (bsum.sum() - gsum[k].sum()) / cnt.sum() for k in cands}
        kb = max(full, key=full.get)
        oof = np.zeros(len(games)); oofe = np.zeros(len(games)); chosen = []
        for f in range(2):
            tr, te = folds != f, folds == f
            k = max(cands, key=lambda k: bsum[tr].sum() - gsum[k][tr].sum())
            chosen.append(list(k))
            oof[te] = bsum[te] - gsum[k][te]
            oofe[te] = besum[te] - esum[k][te]
        gain = oof.sum() / cnt.sum()
        bs = [oof[s].sum() / cnt[s].sum() for s in (RNG.integers(0, len(games), len(games)) for _ in range(2000))]
        ge = oofe.sum() / ecnt.sum()
        bse = [oofe[s].sum() / ecnt[s].sum() for s in (RNG.integers(0, len(games), len(games)) for _ in range(2000))]
        res[kind] = dict(insample_best=list(kb), insample_gain=float(full[kb]), crossfit_choices=chosen,
                         crossfit_gain=float(gain), ci=[float(np.quantile(bs, .025)), float(np.quantile(bs, .975))],
                         se=float(np.std(bs)), enemy_crossfit_gain=float(ge),
                         enemy_ci=[float(np.quantile(bse, .025)), float(np.quantile(bse, .975))])
        if kind == "lib":
            res[kind]["lib_alone_nll_best"] = float(full[kb] * -1 + base.mean())
    return res


def main():
    head, games = deals("h5")
    rows = library()
    perm = mirror_perm(head)
    keys, y, info, live, pred, root, tok = load()
    # Alignment: labels equal the panel deal at (seat, slot) for every root.
    gidx = {g["g"]: g["idx"] for g in games}
    for i in range(0, len(keys), 97):
        v = keys[i, 2]
        for t in range(75):
            a = (t + (v + 1) * 25) % 100
            assert y[i, t] == rows[gidx[keys[i, 0]][a // 25], a % 25], "label alignment"
    p0 = pool_rows(head, rows, 0)
    fam0 = set(family(p0, perm))
    true_fams = set(family(rows[np.array([g["idx"] for g in games]).ravel()], perm))
    assert not (fam0 & true_fams), "leak: an h5 layout family is in the particle pool"
    assert np.isin(np.array([g["idx"] for g in games]).ravel(), head["pools"][1]).all()
    M = masks(info)
    assert (M[root, tok, y[root, tok]] == 1).all()
    folds = (np.random.default_rng(7).random(400) < .5).astype(int)
    out = dict(games=400, roots=int(len(keys)), pieces=int(len(root)),
               note="particles exclude every h5 layout family; the leaky split-1 arm is diagnosis only")
    out["primary"] = run("split0 pool + mirrors", p0, keys, y, M, live, pred, root, tok, folds)
    print(json.dumps(out["primary"], indent=1), flush=True)
    if "--diag" in sys.argv:
        out["diag_leaky_split1"] = run("split1 pool + mirrors (contains true layouts; diagnosis only)",
                                       pool_rows(head, rows, 1), keys, y, M, live, pred, root, tok, folds)
        print(json.dumps(out["diag_leaky_split1"], indent=1))
    (OUT / "p4.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

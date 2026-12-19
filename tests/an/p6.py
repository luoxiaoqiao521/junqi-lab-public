"""P6: zero-game conversion for B5 (layout search).

Question: in HV3 four-dark self-play (j0, split 0) how much does a team's score depend on its own layouts?
Unit = game (each game appears once; bootstrap by game). Team-0 score y in {1, .5, 0}; truncated games dropped (P31).
Within a game both teams are the same player, so own-vs-opponent layout contrasts are paired by construction.
Model per feature: y - .5 = a + b*[team0 moves first] + sum_c beta_c * (n_team0(c) - n_team1(c)), reference class dropped.
beta_c is the per-seat effect (team score units) of a seat holding class c instead of the reference class.
Decision quantity: gain of a team that puts BOTH seats in the best class vs. library-distributed layouts
  G = 2 * (beta_best - sum_c pi_c beta_c), pi = class frequency in the dealt pool.
Selection is cross-fitted (best class chosen on half A, effect measured on half B, and the reverse).
Also per-layout quality spread tau via split-half covariance, and a cross-fit top-decile library selection gain.
"""
import json
import numpy as np
from common import OUT, library, deals, features

RNG = np.random.default_rng(20261217)
B = 2000


def load():
    head, games = deals("j0")
    rows = library()
    f = features(rows, head)
    games = [g for g in games if g["result"] in (1, 2, 3)]
    idx = np.array([g["idx"] for g in games])
    first = np.array([g["first"] for g in games])
    res = np.array([g["result"] for g in games])
    y = np.where(res == 1, 1.0, np.where(res == 2, 0.0, 0.5))
    return head, rows, f, idx, first, y


def classes(f):
    c = {}
    c["big_front2"] = (np.clip(f["big_front2"], 1, 4) - 1, ["0-1", "2", "3", "4"])
    c["big_front3"] = (np.clip(f["big_front3"], 2, 4) - 2, ["0-2", "3", "4"])
    c["marshal_row"] = (np.clip(f["marshal_row"], 0, 2), ["0", "1", "2+"])
    c["mines_by_flag"] = (f["mines_by_flag"], ["0", "1", "2", "3"])
    c["R1_4"] = (f["R1_4"].astype(int), ["no", "yes"])
    c["R2"] = (f["R2"].astype(int), ["no", "yes"])
    c["R3"] = (f["R3"].astype(int), ["no", "yes"])
    c["R4"] = (f["R4"].astype(int), ["no", "yes"])
    c["R5"] = (f["R5"].astype(int), ["no", "yes"])
    c["eng_front2"] = (np.clip(f["eng_front2"], 0, 2), ["0", "1", "2+"])
    c["flag_left"] = (f["flag_left"].astype(int), ["right", "left"])
    c["bombs_front3"] = (f["bombs_front3"], ["0", "1", "2"])
    return c


def design(cls, k, idx, first):
    """Game-level design: intercept, team0-first, then class contrasts (team0 minus team1), ref = class 0."""
    lab = cls[idx]  # (games, 4)
    X = [np.ones(len(idx)), (first % 2 == 0).astype(float) - .5]
    for c in range(1, k):
        X.append((lab[:, 0] == c).astype(float) + (lab[:, 2] == c) - (lab[:, 1] == c) - (lab[:, 3] == c))
    return np.column_stack(X)


def fit(X, y):
    return np.linalg.lstsq(X, y - .5, rcond=None)[0]


def class_gain(beta_c, pi):
    """beta_c includes 0 for the reference. Returns best, worst class, spread, two-seat gain vs pool mix."""
    best, worst = int(np.argmax(beta_c)), int(np.argmin(beta_c))
    return best, worst, beta_c[best] - beta_c[worst], 2 * (beta_c[best] - pi @ beta_c)


def analyse(name, cls, labels, idx, first, y):
    k = len(labels)
    X = design(cls, k, idx, first)
    pi = np.bincount(cls[idx].ravel(), minlength=k) / idx.size
    beta = fit(X, y)
    bc = np.concatenate([[0], beta[2:]])
    best, worst, spread, gain = class_gain(bc, pi)
    n = len(y)
    boots = []
    for _ in range(B):
        s = RNG.integers(0, n, n)
        b = fit(X[s], y[s])
        c = np.concatenate([[0], b[2:]])
        boots.append([c[best] - c[worst], 2 * (c[best] - pi @ c)] + list(c - pi @ c))
    boots = np.array(boots)
    # Cross-fit: choose best class on one half, measure the two-seat gain on the other half.
    cross = []
    for rep in range(20):
        perm = RNG.permutation(n)
        for a, b in [(perm[: n // 2], perm[n // 2:]), (perm[n // 2:], perm[: n // 2])]:
            ca = np.concatenate([[0], fit(X[a], y[a])[2:]])
            cb = np.concatenate([[0], fit(X[b], y[b])[2:]])
            cross.append(2 * (cb[int(np.argmax(ca))] - pi @ cb))
    ci = lambda v: [float(np.quantile(v, .025)), float(np.quantile(v, .975))]
    rel = bc - pi @ bc
    return dict(feature=name, labels=labels, pool_share=pi.round(4).tolist(),
                per_seat_vs_pool=rel.round(4).tolist(),
                per_seat_vs_pool_ci=[ci(boots[:, 2 + j]) for j in range(k)],
                best=labels[best], worst=labels[worst], spread_best_minus_worst=float(spread),
                spread_ci=ci(boots[:, 0]), two_seat_gain_best_vs_pool=float(gain), gain_ci=ci(boots[:, 1]),
                crossfit_two_seat_gain=float(np.mean(cross)), first_mover=float(beta[1]))


def joint(cl, idx, first, y):
    """All class contrasts in one regression (controls each feature for the others)."""
    cols, names = [np.ones(len(y)), (first % 2 == 0).astype(float) - .5], ["const", "first"]
    for name, (cls, labels) in cl.items():
        if name in ("R1_4", "big_front3"):
            continue  # collinear with components / big_front2
        X = design(cls, len(labels), idx, first)
        cols += list(X[:, 2:].T)
        names += [f"{name}={labels[c]}" for c in range(1, len(labels))]
    X = np.column_stack(cols)
    beta = fit(X, y)
    n = len(y)
    bs = np.array([fit(X[s], y[s]) for s in (RNG.integers(0, n, n) for _ in range(500))])
    se = bs.std(0)
    return [dict(term=t, beta=float(b), se=float(s), z=float(b / s) if s > 0 else 0.) for t, b, s in zip(names, beta, se)]


def per_layout(idx, first, y, pool, r14):
    """Per-layout seat score (team perspective, first-mover adjusted). Split-half covariance estimates the
    variance of true layout effects; cross-fit top-decile selection measures realisable library selection."""
    n = len(y)
    fm = (first % 2 == 0).astype(float) - .5
    b = np.polyfit(fm, y - .5, 1)[0]
    r = (y - .5) - b * fm  # team0 residual
    seat_sign = np.array([1, -1, 1, -1])
    L = idx.ravel()
    val = (r[:, None] * seat_sign[None, :]).ravel()
    gid = np.repeat(np.arange(n), 4)
    out = dict(first_mover_slope=float(b), layouts=int(len(np.unique(L))), seat_obs=int(L.size))
    taus, sel, sel10 = [], [], []
    for rep in range(50):
        half = RNG.random(n) < .5
        h = half[gid]
        sa = np.bincount(L[h], val[h], minlength=1615); na = np.bincount(L[h], minlength=1615)
        sb = np.bincount(L[~h], val[~h], minlength=1615); nb = np.bincount(L[~h], minlength=1615)
        ok = (na > 0) & (nb > 0)
        ma, mb = sa[ok] / na[ok], sb[ok] / nb[ok]
        taus.append(np.cov(ma, mb)[0, 1])
        # Shrunk ranking on A; realised mean on B of the top decile vs all (weighted by B count).
        for frac, acc in [(.25, sel), (.10, sel10)]:
            top = ma >= np.quantile(ma, 1 - frac)
            acc.append((sb[ok][top].sum() / nb[ok][top].sum() - sb[ok].sum() / nb[ok].sum()))
    tau2 = float(np.mean(taus))
    out.update(tau2=tau2, tau=float(np.sqrt(max(tau2, 0))), tau2_sd_over_halves=float(np.std(taus)),
               crossfit_top25_per_seat=float(np.mean(sel)), crossfit_top10_per_seat=float(np.mean(sel10)),
               mean_obs_per_layout=float(L.size / len(np.unique(L))))
    # Bootstrap by game (halves assigned per ORIGINAL game, so a resampled duplicate never sits in both halves):
    # CI for tau2, for the cross-fit top-decile library selection, and for the same restricted to R1-R4 layouts.
    tb, sb10, sb10r = [], [], []
    for _ in range(300):
        s = RNG.integers(0, n, n)
        h = np.repeat((RNG.random(n) < .5)[s], 4)
        Ls, vs = idx[s].ravel(), (r[s][:, None] * seat_sign[None, :]).ravel()
        sa = np.bincount(Ls[h], vs[h], minlength=1615); na = np.bincount(Ls[h], minlength=1615)
        sb = np.bincount(Ls[~h], vs[~h], minlength=1615); nb = np.bincount(Ls[~h], minlength=1615)
        ok = (na > 0) & (nb > 0)
        ma = sa[ok] / na[ok]
        tb.append(np.cov(ma, sb[ok] / nb[ok])[0, 1])
        base = sb[ok].sum() / nb[ok].sum()
        top = ma >= np.quantile(ma, .9)
        sb10.append(sb[ok][top].sum() / nb[ok][top].sum() - base)
        okr = ok & r14
        mar = sa[okr] / na[okr]
        topr = mar >= np.quantile(mar, .9)
        sb10r.append(sb[okr][topr].sum() / nb[okr][topr].sum() - base)
    q = lambda v: [float(np.quantile(v, .025)), float(np.quantile(v, .975))]
    out["tau2_ci"] = q(tb)
    out["boot_top10_per_seat"] = [float(np.mean(sb10))] + q(sb10)
    out["boot_top10_R1_4_per_seat"] = [float(np.mean(sb10r))] + q(sb10r)
    out["boot_top10_R1_4_two_seat"] = [2 * float(np.mean(sb10r))] + [2 * x for x in q(sb10r)]
    # Oracle selection value if true effects were known: E[top 10% of N(0, tau)] = 1.755 tau per seat.
    out["oracle_top10_two_seat"] = 2 * 1.755 * out["tau"]
    return out


def feature_select(cl, idx, first, y, r14):
    """Cross-fit feature-guided choice: fit the joint class regression on half A, score every R1-R4 layout,
    take the top decile, and measure those layouts' realised seat score on half B (bootstrap by game)."""
    names = [k for k in cl if k not in ("R1_4", "big_front3")]
    lay = [np.ones(1615)]
    for k in names:
        cls, labels = cl[k]
        lay += [(cls == c).astype(float) for c in range(1, len(labels))]
    lay = np.column_stack(lay)[:, 1:]  # per-layout class indicators (no intercept)
    gX = []
    for k in names:
        cls, labels = cl[k]
        gX.append(design(cls, len(labels), idx, first)[:, 2:])
    X = np.column_stack([np.ones(len(y)), (first % 2 == 0).astype(float) - .5] + gX)
    n = len(y)
    fm = X[:, 1]
    sign = np.array([1, -1, 1, -1])
    out = []
    for _ in range(200):
        s = RNG.integers(0, n, n)
        half = (RNG.random(n) < .5)[s]
        a, b = s[half], s[~half]
        beta = fit(X[a], y[a])
        score = lay @ beta[2:]
        cand = np.flatnonzero(r14 & np.isin(np.arange(1615), np.unique(idx)))
        top = cand[score[cand] >= np.quantile(score[cand], .9)]
        rb = (y[b] - .5) - beta[1] * fm[b]
        v = (rb[:, None] * sign).ravel(); L = idx[b].ravel()
        m = np.isin(L, top)
        out.append(v[m].mean() - v.mean())
    q = [float(np.quantile(out, .025)), float(np.quantile(out, .975))]
    return dict(per_seat=[float(np.mean(out))] + q, two_seat=[2 * float(np.mean(out))] + [2 * x for x in q])


def main():
    head, rows, f, idx, first, y = load()
    pool = np.array(head["pools"][0])
    assert np.isin(idx, pool).all(), "j0 deals must come from split-0 pool"
    cl = classes(f)
    res = dict(games=int(len(y)), dropped_truncated=12, draws=int((y == .5).sum()),
               team0_mean=float(y.mean()), pool0_layouts=int(len(pool)),
               pool0_R1_4_share=float(f["R1_4"][pool].mean()))
    res["features"] = [analyse(k, c, l, idx, first, y) for k, (c, l) in cl.items()]
    res["joint"] = joint(cl, idx, first, y)
    res["per_layout"] = per_layout(idx, first, y, pool, f["R1_4"])
    res["feature_select_top10_R1_4"] = feature_select(cl, idx, first, y, f["R1_4"])
    print("feature-guided", res["feature_select_top10_R1_4"])
    (OUT / "p6.json").write_text(json.dumps(res, indent=1))
    for r in res["features"]:
        print(f"{r['feature']:14s} best={r['best']:5s} worst={r['worst']:5s} spread={r['spread_best_minus_worst']:+.4f} "
              f"[{r['spread_ci'][0]:+.4f},{r['spread_ci'][1]:+.4f}] 2seat_gain={r['two_seat_gain_best_vs_pool']:+.4f} "
              f"[{r['gain_ci'][0]:+.4f},{r['gain_ci'][1]:+.4f}] crossfit={r['crossfit_two_seat_gain']:+.4f} "
              f"rel={r['per_seat_vs_pool']} share={r['pool_share']}")
    for j in res["joint"]:
        print(f"  {j['term']:18s} {j['beta']:+.4f} se {j['se']:.4f} z {j['z']:+.2f}")
    print(json.dumps(res["per_layout"], indent=1))
    print({k: res[k] for k in ("games", "draws", "team0_mean", "pool0_layouts", "pool0_R1_4_share")})


if __name__ == "__main__":
    main()

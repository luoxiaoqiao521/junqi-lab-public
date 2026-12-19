"""VAL1': continuation value of losing a big piece on a hidden defender (HV8 self-play j1), zero new games.

  analyze.py <events.f64> <j1.f32> <c1w.model> <cache_dir> <out.json>

events.f64 = tests/fw1/arena.cpp `events` rows (local, referee side). j1 rows give the attacker's pre-attack C1w
win probability (LR1 in-sample 3-param fit, win ~ 1 + hand/10 + r; same r cache as LR1/MD1).
(a) matched event study: score of the attacker team when the hidden defender happened to be a bomb / marshal /
    mine / flag vs "other", inside cells (attacker rank, ply bucket, p(bomb) bucket, non-marshal material bucket),
    weights = treated counts, game-clustered bootstrap SE; dominance premium; implied table value that reproduces
    the measured differences under the C1w logistic.
(c) decomposition for marshal attacks before ply 60: (1) expected table material, (2) probability-space backup on
    the same table, (3) empirical per-defender-rank values (final score minus pre-attack C1w probability).
(b) exploration rows count.
Prints and writes aggregates only.
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location("lr1", Path(__file__).resolve().parents[1] / "lr1" / "analyze.py")
lr1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lr1)

EV_COLS = 30
(E_GAME, E_PLY, E_SEAT, E_TEAM, E_CODE, E_EXPL, E_ATT, E_DEF, E_OUT, E_RES, E_OWNM, E_ENEMYM, E_HAND, E_LEAF,
 E_NONM, E_SEATM, E_FLAGREV, E_PLIES) = range(18)
E_P = 18
FLAG, MINE, BOMB, ENGINEER, DIVISION, CORPS, MARSHAL = 0, 1, 2, 3, 9, 10, 11
VALUES = np.array([0, 2.2, 7.6, 4.9, 1.15, 1.65, 2.45, 3.5, 4.8, 6.5, 9.2, 12.2])  # arena stdout (cfg.value.values)
EXPOSURE = 1.5
ATT_WINS, DEF_WINS, BOTH = 1, 2, 3
KB = lr1.KB  # engine's own hand slope per 10 units (leaf ~ 23 units per logit)
PLY_EDGES = [0, 20, 40, 60, 100, 10 ** 6]
PB_EDGES = [0, .05, .10, .15, 1.01]
MAT_EDGES = [-1e9, -6, -2, 2, 6, 1e9]
CLASSES = ("bomb", "marshal", "mine", "flag", "other")
REPS = 400
SEED = 20261218


def def_class(d):
    return np.select([d == BOMB, d == MARSHAL, d == MINE, d == FLAG], [0, 1, 2, 3], 4)


def sig(x):
    return 1 / (1 + np.exp(-x))


def table_delta(att, k, flagrev, vals, outcome):
    """Table hand change for the attacker team if the defender is rank k (vectorized over events)."""
    o = outcome[att, k]
    va, vk = vals[att], vals[k]
    exp_own = np.where((att == MARSHAL) & (flagrev == 0), EXPOSURE, 0.)
    exp_enemy = np.where(k == MARSHAL, EXPOSURE, 0.)
    return np.select([o == ATT_WINS, o == DEF_WINS, o == BOTH],
                     [vk, -va - exp_own, vk - va - exp_own + exp_enemy], 0.)


def matched(y, cls, cell, w, x, base=4):
    """Treated-weighted mean of (mean_y[x, cell] - mean_y[base, cell]) over cells holding both classes."""
    nc = int(cell.max()) + 1
    def m(c):
        s = cls == c
        n = np.bincount(cell[s], w[s], nc)
        t = np.bincount(cell[s], w[s] * y[s], nc)
        return n, t
    nx, tx = m(x)
    nb, tb = m(base)
    ok = (nx > 0) & (nb > 0)
    if nx[ok].sum() == 0:
        return np.nan, 0.
    d = tx[ok] / nx[ok] - tb[ok] / nb[ok]
    return float((nx[ok] * d).sum() / nx[ok].sum()), float(nx[ok].sum() / max(nx.sum(), 1e-9))


def boot(fn, game, reps=REPS):
    ids, inv = np.unique(game, return_inverse=True)
    rng = np.random.default_rng(SEED)
    point = fn(np.ones(len(game)))
    draws = []
    for _ in range(reps):
        cnt = np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids)).astype(float)
        draws.append(fn(cnt[inv]))
    draws = np.array(draws)
    return point, np.nanstd(draws, axis=0)


def outcome_map(E):
    out = np.zeros((12, 12), dtype=int)
    att, dfn, o = E[:, E_ATT].astype(int), E[:, E_DEF].astype(int), E[:, E_OUT].astype(int)
    for a in (DIVISION, CORPS, MARSHAL):
        for k in range(12):
            s = (att == a) & (dfn == k)
            if s.any():
                u = np.unique(o[s])
                assert len(u) == 1, ("outcome not deterministic", a, k, u)
                out[a, k] = u[0]
    # ranks never met in the data: by rank order (bomb both, mine defender, equal both)
    for a in (DIVISION, CORPS, MARSHAL):
        for k in range(12):
            if out[a, k] == 0:
                out[a, k] = BOTH if k in (BOMB, a) else DEF_WINS if k == MINE or k > a else ATT_WINS
    return out


def main(events, j1, model, cache_dir, dest):
    E = np.fromfile(events, dtype=np.float64)
    assert E.size % EV_COLS == 0
    E = E.reshape(-1, EV_COLS)
    us, them, checks = lr1.load(j1)
    w_rows = (us[:, lr1.C_RES].astype(np.float64) + 1) / 2
    r = lr1.c1w_r(us, them, model, Path(cache_dir) / "c1w_r.npy")
    one, hand = np.ones(len(w_rows)), us[:, lr1.HAND].astype(np.float64) / 10
    beta, _ = lr1.hv2fit.logistic(np.c_[one, hand, r], w_rows)
    logit_rows = np.c_[one, hand, r] @ beta
    key_rows = us[:, lr1.C_GAME].astype(np.int64) * 100000 + us[:, lr1.C_PLY2].astype(np.int64)
    order = np.argsort(key_rows)
    key_ev = E[:, E_GAME].astype(np.int64) * 100000 + E[:, E_PLY].astype(np.int64)
    pos = order[np.searchsorted(key_rows, key_ev, sorter=order)]
    assert np.array_equal(key_rows[pos], key_ev), "event without its j1 row"
    row_team = us[pos, lr1.C_TEAM].astype(int)
    assert np.array_equal(row_team, E[:, E_TEAM].astype(int)), "row team is not the attacker team"
    hand_gap = float(np.max(np.abs(us[pos, lr1.HAND] - E[:, E_HAND])))
    res_gap = int(np.sum(us[pos, lr1.C_RES] != E[:, E_RES]))
    ell = logit_rows[pos]
    p_pre = sig(ell)
    # post-attack C1w (next ply's row, from whichever seat decides; turned to the attacker team)
    nxt = np.searchsorted(key_rows, key_ev + 1, sorter=order)
    nxt = np.minimum(nxt, len(order) - 1)
    pos1 = order[nxt]
    has1 = key_rows[pos1] == key_ev + 1
    p1 = sig(logit_rows[pos1])
    p_post = np.where(us[pos1, lr1.C_TEAM].astype(int) == E[:, E_TEAM].astype(int), p1, 1 - p1)

    y = (E[:, E_RES] + 1) / 2
    game = E[:, E_GAME].astype(np.int64)
    att, dfn = E[:, E_ATT].astype(int), E[:, E_DEF].astype(int)
    ply = E[:, E_PLY]
    P = E[:, E_P:E_P + 12]
    cls = def_class(dfn)
    plyb = np.digitize(ply, PLY_EDGES[1:-1])
    pbb = np.digitize(P[:, BOMB], PB_EDGES[1:-1])
    matb = np.digitize(E[:, E_NONM], MAT_EDGES[1:-1])
    attb = np.select([att == DIVISION, att == CORPS], [0, 1], 2)
    cell = ((attb * 5 + plyb) * 4 + pbb) * 5 + matb
    outm = outcome_map(E)
    flagrev = E[:, E_FLAGREV]
    res = dict(events=int(len(E)), games=int(len(np.unique(game))), hand_gap=hand_gap, result_mismatch=res_gap,
               c1w_beta=[round(float(b), 4) for b in beta], post_row_found=float(has1.mean()),
               player_codes={int(c): int((E[:, E_CODE] == c).sum()) for c in np.unique(E[:, E_CODE])})

    # ---------- descriptive: per attacker rank, class shares, raw score, p(bomb)
    desc = {}
    for a, name in ((MARSHAL, "marshal"), (CORPS, "corps"), (DIVISION, "division")):
        s = att == a
        desc[name] = dict(n=int(s.sum()), ply_lt40=round(float(np.mean(ply[s] < 40)), 3),
                          share={c: round(float(np.mean(cls[s] == i)), 4) for i, c in enumerate(CLASSES)},
                          raw_score={c: round(float(y[s & (cls == i)].mean()), 4) if (s & (cls == i)).any() else None
                                     for i, c in enumerate(CLASSES)},
                          mean_pbomb=round(float(P[s, BOMB].mean()), 4),
                          pbomb_when_bomb=round(float(P[s & (dfn == BOMB), BOMB].mean()), 4),
                          pbomb_buckets=[int(np.sum(s & (pbb == b))) for b in range(4)],
                          p_pre=round(float(p_pre[s].mean()), 4))
    res["describe"] = desc

    # ---------- (a) matched differences vs "other", measured and table-predicted (score units)
    T_true = sig(ell + KB * table_delta(att, dfn, flagrev, VALUES, outm) / 10) - p_pre

    def est_a(wt):
        out = []
        for a in (MARSHAL, CORPS, DIVISION):
            s = att == a
            for x in range(4):
                d, _ = matched(y[s], cls[s], cell[s], wt[s], x)
                t, _ = matched(T_true[s], cls[s], cell[s], wt[s], x)
                rr, _ = matched((y - p_pre)[s], cls[s], cell[s], wt[s], x)
                out += [d, t, rr]
        return np.array(out)

    pt, se = boot(est_a, game)
    a_tab = {}
    i = 0
    for name in ("marshal", "corps", "division"):
        for x in range(4):
            s_att = att == {"marshal": MARSHAL, "corps": CORPS, "division": DIVISION}[name]
            _, cover = matched(y[s_att], cls[s_att], cell[s_att], np.ones(int(s_att.sum())), x)
            a_tab[f"{name}:{CLASSES[x]}"] = dict(n=int(np.sum(s_att & (cls == x))), cover=round(cover, 3),
                                                 measured=round(pt[i], 4), se=round(se[i], 4),
                                                 table=round(pt[i + 1], 4), table_se=round(se[i + 1], 4),
                                                 gap=round(pt[i] - pt[i + 1], 4),
                                                 resid_vs_pre=round(pt[i + 2], 4))
            i += 3
    res["a_matched_vs_other"] = a_tab

    # gap SE (measured - table) jointly bootstrapped for the marshal classes
    def est_gap(wt):
        s = att == MARSHAL
        o = []
        for x in range(3):
            d, _ = matched(y[s] - T_true[s], cls[s], cell[s], wt[s], x)
            o.append(d)
        lose = np.isin(cls, (0, 2))  # marshal dies, enemy marshal untouched
        c2 = np.where(lose, 0, cls)
        d, _ = matched(y[s], c2[s], cell[s], wt[s], 0)
        t, _ = matched(T_true[s], c2[s], cell[s], wt[s], 0)
        o += [d, t, d - t]
        return np.array(o)

    pg, sg = boot(est_gap, game)
    res["a_marshal_gap"] = dict(bomb=[round(pg[0], 4), round(sg[0], 4)], marshal=[round(pg[1], 4), round(sg[1], 4)],
                                mine=[round(pg[2], 4), round(sg[2], 4)],
                                lose_marshal_measured=[round(pg[3], 4), round(sg[3], 4)],
                                lose_marshal_table=[round(pg[4], 4), round(sg[4], 4)],
                                lose_marshal_gap=[round(pg[5], 4), round(sg[5], 4)])

    # ---------- dominance premium: marshal lost (bomb or mine) vs other, by enemy marshals on board
    enemy = E[:, E_ENEMYM]
    lose = np.isin(cls, (0, 2))
    c2 = np.where(lose, 0, cls)

    def est_dom(wt):
        o = []
        for grp in (enemy >= 1, enemy == 0):
            s = (att == MARSHAL) & grp
            d, _ = matched(y[s], c2[s], cell[s], wt[s], 0)
            t, _ = matched(T_true[s], c2[s], cell[s], wt[s], 0)
            o += [d, t]
        o += [o[0] - o[2], (o[0] - o[1]) - (o[2] - o[3])]
        return np.array(o)

    pd_, sd_ = boot(est_dom, game)
    res["dominance"] = dict(
        n_enemy_ge1=int(np.sum((att == MARSHAL) & lose & (enemy >= 1))),
        n_enemy_0=int(np.sum((att == MARSHAL) & lose & (enemy == 0))),
        enemy_ge1=dict(measured=[round(pd_[0], 4), round(sd_[0], 4)], table=[round(pd_[1], 4), round(sd_[1], 4)]),
        enemy_0=dict(measured=[round(pd_[2], 4), round(sd_[2], 4)], table=[round(pd_[3], 4), round(sd_[3], 4)]),
        premium=[round(pd_[4], 4), round(sd_[4], 4)], premium_beyond_table=[round(pd_[5], 4), round(sd_[5], 4)])

    # ---------- implied marshal value: value x of the attacker's marshal so that the table-predicted matched
    # difference (lost marshal: bomb or mine vs other) equals the measured one; also per class and per slope.
    sM = att == MARSHAL

    def pred_diff(x, slope, cmask_cls):
        v = VALUES.copy()
        v[MARSHAL] = x
        dl = table_delta(att, dfn, flagrev, v, outm)
        dl = np.where(dfn == MARSHAL, table_delta(att, dfn, flagrev, VALUES, outm), dl)  # trades stay symmetric
        T = sig(ell + slope * dl / 10) - p_pre
        d, _ = matched(T[sM], cmask_cls[sM], cell[sM], np.ones(int(sM.sum())), 0)
        return d

    def implied(target, slope, cmask_cls):
        lo, hi = 0., 200.
        if pred_diff(hi, slope, cmask_cls) > target:
            return float("inf")
        for _ in range(60):
            mid = (lo + hi) / 2
            if pred_diff(mid, slope, cmask_cls) > target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    imp = {}
    meas = dict(lost=pg[3], bomb=pt[0], mine=pt[6])
    sem = dict(lost=sg[3], bomb=se[0], mine=se[6])
    for name, cc in (("lost", c2), ("bomb", np.where(cls == 0, 0, np.where(cls == 2, 9, cls))),
                     ("mine", np.where(cls == 2, 0, np.where(cls == 0, 9, cls)))):
        for slope_name, slope in (("kB", KB), ("fit", float(beta[1]))):
            m, s_ = meas[name], sem[name]
            imp[f"{name}:{slope_name}"] = [round(implied(m, slope, cc), 2), round(implied(m + s_, slope, cc), 2),
                                           round(implied(m - s_, slope, cc), 2)]
    res["implied_marshal_value"] = dict(table=12.2, note="[point, at measured+1SE, at measured-1SE]", **imp)

    # material units of the measured gap at the local slope
    s = sM & lose
    dpdh = float(np.mean(KB / 10 * p_pre[s] * (1 - p_pre[s])))
    res["gap_in_units_kB"] = round(pg[5] / dpdh, 2)
    res["dpdh_lose_kB"] = round(dpdh, 5)

    # post-attack check: realized score minus next-ply C1w, by class (marshal attacker)
    post = {}
    for i, c in enumerate(CLASSES):
        m = sM & (cls == i) & has1
        post[c] = [int(m.sum()), round(float((y - p_post)[m].mean()), 4) if m.any() else None,
                   round(float((p_post - p_pre)[m].mean()), 4) if m.any() else None]
    res["post_c1w_resid_marshal"] = dict(cols="[n, mean(score - C1w next ply), mean(C1w next - C1w pre)]", **post)

    # ---------- (c) decomposition, marshal attacks before ply 60
    sc = sM & (ply < 60)
    Pc = P[sc].copy()
    flag_mass = float(Pc[:, FLAG].mean())
    Pc[:, FLAG] = 0
    Pc /= Pc.sum(1, keepdims=True)
    ec, fc = ell[sc], flagrev[sc]
    pc = sig(ec)
    n = int(sc.sum())
    D = np.stack([table_delta(np.full(n, MARSHAL), np.full(n, k), fc, VALUES, outm) for k in range(12)], 1)
    one_ = (Pc * D).sum(1)
    one_p = sig(ec + KB * one_ / 10) - pc
    two = (Pc * (sig(ec[:, None] + KB * D / 10) - pc[:, None])).sum(1)
    resid = (y - p_pre)[sc]
    dc = dfn[sc]

    def emp_vals(wt):
        v = np.zeros(12)
        for k in range(12):
            m = dc == k
            v[k] = (wt[m] * resid[m]).sum() / wt[m].sum() if wt[m].sum() > 0 else 0.
        return v

    def est_c(wt):
        v = emp_vals(wt)
        three = Pc @ v
        W = wt / wt.sum()
        return np.array([(W * one_).sum(), (W * one_p).sum(), (W * two).sum(), (W * three).sum(),
                         (W * (two - one_p)).sum(), (W * (three - two)).sum(),
                         (W * ((one_ > 0) & (three < 0))).sum(), (W * (one_ > 0)).sum(), (W * (three < 0)).sum(),
                         (W * resid).sum()])

    pcv, scv = boot(est_c, game[sc])
    v = emp_vals(np.ones(n))
    names = ["E_table_units", "E_table_prob", "prob_backup", "empirical", "jensen", "mispricing",
             "share_1pos_3neg", "share_1pos", "share_3neg", "mean_resid_realized"]
    res["c_decomposition"] = dict(n=n, flag_mass_dropped=round(flag_mass, 4),
                                  **{k: [round(float(a), 4), round(float(b), 4)] for k, a, b in zip(names, pcv, scv)},
                                  emp_value_by_def_rank={str(k): [int(np.sum(dc == k)), round(float(v[k]), 4)]
                                                         for k in range(12) if np.sum(dc == k)},
                                  belief_mean={str(k): round(float(Pc[:, k].mean()), 4) for k in range(12)},
                                  true_share={str(k): round(float(np.mean(dc == k)), 4) for k in range(12)})

    # ---------- belief calibration at the attacks actually played (selection: optimizer's curse)
    cal = {}
    for aname, a in (("marshal", MARSHAL), ("corps", CORPS), ("division", DIVISION)):
        s = att == a
        rows_ = []
        for bk in range(4):
            m = s & (pbb == bk)
            rows_.append([int(m.sum()), round(float(P[m, BOMB].mean()), 4), round(float(np.mean(dfn[m] == BOMB)), 4)])
        danger = P[s][:, [BOMB, MINE]].sum(1) + np.where(a == MARSHAL, P[s, MARSHAL], P[s][:, a:].sum(1))
        true_d = np.isin(dfn[s], (BOMB, MINE)) | (dfn[s] >= a)
        cal[aname] = dict(pbomb_buckets_n_belief_true=rows_, danger_belief=round(float(danger.mean()), 4),
                          danger_true=round(float(true_d.mean()), 4))
    res["belief_calibration"] = cal

    # ---------- material units of every measured-minus-table gap (local logistic slope, kB)
    units = {}
    for key, cell_ in res["a_matched_vs_other"].items():
        aname, cname = key.split(":")
        a = {"marshal": MARSHAL, "corps": CORPS, "division": DIVISION}[aname]
        m = (att == a) & (cls == CLASSES.index(cname))
        if m.sum() < 50:
            continue
        sl = float(np.mean(KB / 10 * p_pre[m] * (1 - p_pre[m])))
        units[key] = [round(cell_["gap"] / sl, 2), round(cell_["se"] / sl, 2)]
    res["gap_units_kB"] = units

    # ---------- (b) exploration: explored plies whose random near-best move was a marshal attack on a hidden piece
    ex = E[:, E_EXPL] == 1
    X = np.fromfile(str(events) + ".explored", dtype=np.float64).reshape(-1, 7)
    kx = X[:, 0].astype(np.int64) * 100000 + X[:, 1].astype(np.int64)
    px = order[np.searchsorted(key_rows, kx, sorter=order)]
    assert np.array_equal(key_rows[px], kx) and np.array_equal(us[px, lr1.C_TEAM].astype(int), X[:, 2].astype(int))
    rx = (us[px, lr1.C_RES] + 1) / 2 - sig(logit_rows[px])
    treat = (X[:, 4] == 1) & (X[:, 5] == MARSHAL) & (X[:, 6] == 1)
    big = (X[:, 4] == 1) & (X[:, 5] >= DIVISION) & (X[:, 6] == 1) & ~treat

    def est_b(wt):
        def mean(m):
            return (wt[m] * rx[m]).sum() / wt[m].sum()
        ctrl = ~treat & ~big
        return np.array([mean(treat), mean(big), mean(ctrl), mean(treat) - mean(ctrl)])

    pb, sb = boot(est_b, X[:, 0].astype(np.int64))
    res["b_explored"] = dict(explored_plies=int(len(X)), treat_marshal_attack_hidden=int(treat.sum()),
                             other_big_attack_hidden=int(big.sum()), control=int((~treat & ~big).sum()),
                             events_flagged=int(ex.sum()), marshal_events_flagged=int((ex & sM).sum()),
                             resid_treat=[round(pb[0], 4), round(sb[0], 4)], resid_big=[round(pb[1], 4), round(sb[1], 4)],
                             resid_control=[round(pb[2], 4), round(sb[2], 4)], treat_minus_control=[round(pb[3], 4), round(sb[3], 4)],
                             ply_mean_treat=round(float(X[treat, 1].mean()), 1), ply_mean_control=round(float(X[~treat & ~big, 1].mean()), 1))
    txt = json.dumps(res, indent=1)
    print(txt)
    Path(dest).write_text(txt + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])

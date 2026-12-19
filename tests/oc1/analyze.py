"""OC1: optimizer's-curse recalibration probe on HV8 big-piece attacks on hidden pieces (j1), zero new games.

  analyze.py <cands.f64> <cands_search.f64|-> <events.f64> <j1.f32> <c1w.model> <cache_dir> <out.json>

cands.f64 = tests/fw1/arena.cpp `cands` rows (local, referee side; one row per legal marshal/corps/division move onto
an enemy piece hidden to the mover, chosen or not, with the mover's HV8 root belief row of the target and, for C1w
seats, the root shortlist scores). events.f64 = VAL1' rows (cross-check only: chosen rows must equal them).
Labels (truth, referee side) are used only as targets. Model inputs are what the attacker knew: its belief row of the
target, attacker rank, ply (marshal counts in the rows come from the referee state and are not used).
Target class: 0 bomb, 1 mine, 2 defender >= attacker (defender wins or both removed), 3 other (attacker wins).
Danger = classes 0-2 (= collision outcome is not "attacker wins").
Fit set: chosen attacks of C1w seats (codes 0, 2) at non-explored plies. 5 folds by game. Models:
  platt  per (attacker rank x ply bucket) logistic on logit(raw danger), shrunk to identity
  iso    per (attacker rank x phase) isotonic on raw danger
  mlr    per (attacker rank x ply bucket) multinomial logistic on log raw class probabilities, shrunk to identity
  gbdt   LightGBM multiclass on the 12 raw probabilities, raw class probabilities, attacker rank, ply, marshal counts
Reported on held-out folds, library (even index) and chooser (odd index) separately; non-chosen candidates scored by
the same fold's models (trained on chosen rows only); first-order root change-rate on logged shortlists.
Prints and writes aggregates only.
"""
import importlib.util
import json
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
from scipy.optimize import minimize

_spec = importlib.util.spec_from_file_location("lr1", Path(__file__).resolve().parents[1] / "lr1" / "analyze.py")
lr1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lr1)

CD_COLS, EV_COLS = 33, 30
(C_GAME, C_PLY, C_SEAT, C_TEAM, C_CODE, C_EXPL, C_CHOSEN, C_ATT, C_DEF, C_OUT, C_RES, C_OWNM, C_ENM, C_NC, C_SRCH,
 C_IN, C_SC, C_ALT, C_PLAYED, C_SAME, C_PCAND) = range(21)
C_P = 21
E_GAME, E_PLY, E_SEAT, E_CODE, E_EXPL, E_ATT, E_DEF, E_P = 0, 1, 2, 4, 5, 6, 7, 18
FLAG, MINE, BOMB, DIVISION, CORPS, MARSHAL = 0, 1, 2, 9, 10, 11
ATT_WINS, DEF_WINS, BOTH = 1, 2, 3
VALUES = np.array([0, 2.2, 7.6, 4.9, 1.15, 1.65, 2.45, 3.5, 4.8, 6.5, 9.2, 12.2])
EXPOSURE = 1.5
PLY_EDGES = [20, 40, 60, 100]
PHASE_EDGES = [40, 100]
PB_EDGES = [.05, .10, .15]
ATTS = ((MARSHAL, "marshal"), (CORPS, "corps"), (DIVISION, "division"))
MODELS = ("platt", "iso", "mlr", "gbdt")
SEED = 20261218
EPS = 1e-4
REPS = 200


def sig(x):
    return 1 / (1 + np.exp(-x))


def classes(att, dfn):
    return np.select([dfn == BOMB, dfn == MINE, dfn >= att], [0, 1, 2], 3)


def raw_q(P, att):
    stronger = np.array([P[i, a:].sum() for i, a in enumerate(att)])
    q = np.c_[P[:, BOMB], P[:, MINE], stronger, np.zeros(len(P))]
    q[:, 3] = np.clip(1 - q[:, :3].sum(1), 0, 1)
    return q / q.sum(1, keepdims=True)


def table_delta(att, k, flagrev, outcome):
    o = outcome[att, k]
    va, vk = VALUES[att], VALUES[k]
    exp_own = np.where((att == MARSHAL) & (flagrev == 0), EXPOSURE, 0.)
    exp_enemy = np.where(k == MARSHAL, EXPOSURE, 0.)
    return np.select([o == ATT_WINS, o == DEF_WINS, o == BOTH], [vk, -va - exp_own, vk - va - exp_own + exp_enemy], 0.)


def outcome_map():
    out = np.zeros((12, 12), dtype=int)
    for a in (DIVISION, CORPS, MARSHAL):
        for k in range(12):
            out[a, k] = BOTH if k in (BOMB, a) else DEF_WINS if k == MINE or k > a else ATT_WINS
    return out


def class_delta(P, att, flagrev, outm):
    """Expected table change per target class under the raw within-class split -> (n, 4)."""
    D = np.stack([table_delta(att, np.full(len(att), k), flagrev, outm) for k in range(12)], 1)
    cls_of = np.stack([classes(att, np.full(len(att), k)) for k in range(12)], 1)
    out = np.zeros((len(P), 4))
    for c in range(4):
        m = cls_of == c
        w = np.where(m, P, 0.)
        s = w.sum(1)
        # class with no raw mass: plain average of its member ranks
        avg = np.where(m, D, 0.).sum(1) / np.maximum(m.sum(1), 1)
        out[:, c] = np.where(s > 1e-12, (w * D).sum(1) / np.maximum(s, 1e-12), avg)
    return out


def ll_bin(p, y):
    p = np.clip(p, EPS, 1 - EPS)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def ece(p, y, bins=10):
    idx = np.minimum((p * bins).astype(int), bins - 1)
    n = np.bincount(idx, minlength=bins)
    sp = np.bincount(idx, p, bins)
    sy = np.bincount(idx, y, bins)
    ok = n > 0
    return float(np.sum(np.abs(sp[ok] - sy[ok])) / len(p))


# ---------------------------------------------------------------- models
def fit_platt(d, y, lam=5.0):
    x = np.log(np.clip(d, EPS, 1 - EPS) / np.clip(1 - d, EPS, 1))
    X = np.c_[np.ones(len(x)), x]
    b0 = np.array([0., 1.])

    def f(b):
        z = X @ b
        l = np.logaddexp(0, z) - y * z
        g = X.T @ (sig(z) - y)
        return l.sum() + lam * np.sum((b - b0) ** 2), g + 2 * lam * (b - b0)
    return minimize(f, b0, jac=True, method="L-BFGS-B").x


def pred_platt(b, d):
    x = np.log(np.clip(d, EPS, 1 - EPS) / np.clip(1 - d, EPS, 1))
    return sig(b[0] + b[1] * x)


def fit_iso(d, y):
    o = np.argsort(d, kind="stable")
    xs, ys = d[o], y[o].astype(float)
    vals, wts, ends = [], [], []
    for i in range(len(xs)):
        vals.append(ys[i]); wts.append(1.); ends.append(i)
        while len(vals) > 1 and vals[-2] >= vals[-1]:
            v = (vals[-2] * wts[-2] + vals[-1] * wts[-1]) / (wts[-2] + wts[-1])
            w = wts[-2] + wts[-1]
            vals[-2:] = [v]; wts[-2:] = [w]; ends[-2:] = [ends[-1]]
    starts = [0] + [e + 1 for e in ends[:-1]]
    knots_x, knots_y = [], []
    for s, e, v in zip(starts, ends, vals):
        knots_x += [xs[s], xs[e]]; knots_y += [v, v]
    return np.array(knots_x), np.array(knots_y)


def pred_iso(m, d):
    kx, ky = m
    return np.clip(np.interp(d, kx, ky), 2e-3, 1 - 2e-3)


def fit_mlr(q, c, lam=5.0):
    X = np.c_[np.ones(len(q)), np.log(np.clip(q, EPS, 1))]
    W0 = np.zeros((5, 4))
    W0[1:] = np.eye(4)
    Y = np.eye(4)[c]

    def f(w):
        W = w.reshape(5, 4)
        Z = X @ W
        Z -= Z.max(1, keepdims=True)
        lse = np.log(np.exp(Z).sum(1))
        Pm = np.exp(Z - lse[:, None])
        l = (lse - (Z * Y).sum(1)).sum() + lam * np.sum((W - W0) ** 2)
        g = X.T @ (Pm - Y) + 2 * lam * (W - W0)
        return l, g.ravel()
    return minimize(f, W0.ravel(), jac=True, method="L-BFGS-B").x.reshape(5, 4)


def pred_mlr(W, q):
    Z = np.c_[np.ones(len(q)), np.log(np.clip(q, EPS, 1))] @ W
    Z -= Z.max(1, keepdims=True)
    e = np.exp(Z)
    return e / e.sum(1, keepdims=True)


def gbdt_x(P, q, att, ply):
    return np.c_[P, q, att, ply].astype(np.float32)


def split_danger(q, d):
    """Danger-only model -> class probabilities, raw within-danger proportions kept."""
    raw_d = np.maximum(q[:, :3].sum(1), 1e-12)
    out = np.empty_like(q)
    out[:, :3] = q[:, :3] / raw_d[:, None] * d[:, None]
    out[:, 3] = 1 - d
    return out


class Recal:
    """All four models fitted on one training set of chosen attacks."""

    def __init__(self, q, c, att, ply, gx):
        g_ply = group(att, ply, PLY_EDGES)
        g_ph = group(att, ply, PHASE_EDGES)
        d = q[:, :3].sum(1)
        y = (c < 3).astype(float)
        self.platt = {g: fit_platt(d[g_ply == g], y[g_ply == g]) for g in np.unique(g_ply)}
        self.iso = {g: fit_iso(d[g_ph == g], y[g_ph == g]) for g in np.unique(g_ph)}
        self.mlr = {g: fit_mlr(q[g_ply == g], c[g_ply == g]) for g in np.unique(g_ply)}
        params = dict(objective="multiclass", num_class=4, learning_rate=.05, num_leaves=15, min_data_in_leaf=200,
                      lambda_l2=1.0, feature_fraction=.8, bagging_fraction=.8, bagging_freq=1, seed=SEED,
                      verbose=-1, num_threads=8)
        self.gbdt = lgb.train(params, lgb.Dataset(gx, c), num_boost_round=300)

    def predict(self, q, att, ply, gx):
        g_ply = group(att, ply, PLY_EDGES)
        g_ph = group(att, ply, PHASE_EDGES)
        d = q[:, :3].sum(1)
        out = {}
        dp = d.copy()
        for g, b in self.platt.items():
            m = g_ply == g
            dp[m] = pred_platt(b, d[m])
        out["platt"] = split_danger(q, dp)
        di = d.copy()
        for g, mm in self.iso.items():
            m = g_ph == g
            di[m] = pred_iso(mm, d[m])
        out["iso"] = split_danger(q, di)
        qm = q.copy()
        for g, W in self.mlr.items():
            m = g_ply == g
            qm[m] = pred_mlr(W, q[m])
        out["mlr"] = qm
        out["gbdt"] = self.gbdt.predict(gx)
        return out


def group(att, ply, edges):
    ab = np.select([att == DIVISION, att == CORPS], [0, 1], 2)
    return ab * 10 + np.digitize(ply, edges)


# ---------------------------------------------------------------- reporting helpers
def danger_metrics(q_raw, preds, c, m):
    y = (c[m] < 3).astype(float)
    out = dict(n=int(m.sum()), true=round(float(y.mean()), 4))
    d_raw = q_raw[m, :3].sum(1)
    base = float(ll_bin(d_raw, y).mean())
    out["raw"] = dict(mean=round(float(d_raw.mean()), 4), ll=round(base, 4), ece=round(ece(d_raw, y), 4),
                      ll4=round(float(-np.log(np.clip(q_raw[m][np.arange(m.sum()), c[m]], EPS, 1)).mean()), 4))
    for k, q in preds.items():
        d = np.clip(q[m, :3].sum(1), EPS, 1 - EPS)
        ll = float(ll_bin(d, y).mean())
        out[k] = dict(mean=round(float(d.mean()), 4), ll=round(ll, 4), ll_gain=round(1 - ll / base, 4),
                      ece=round(ece(d, y), 4),
                      ll4=round(float(-np.log(np.clip(q[m][np.arange(m.sum()), c[m]], EPS, 1)).mean()), 4))
    return out


def bucket_table(q_raw, preds, c, m, keys=("mlr", "gbdt")):
    """By raw p(bomb) bucket: n, raw p(bomb), recal p(bomb), true bomb; raw danger, recal danger, true danger."""
    pbb = np.digitize(q_raw[:, 0], PB_EDGES)
    rows = []
    for b in range(4):
        s = m & (pbb == b)
        if not s.any():
            rows.append(None)
            continue
        r = dict(n=int(s.sum()), pbomb_raw=round(float(q_raw[s, 0].mean()), 4),
                 bomb_true=round(float(np.mean(c[s] == 0)), 4), danger_raw=round(float(q_raw[s, :3].sum(1).mean()), 4),
                 danger_true=round(float(np.mean(c[s] < 3)), 4))
        for k in keys:
            r[f"pbomb_{k}"] = round(float(preds[k][s, 0].mean()), 4)
            r[f"danger_{k}"] = round(float(preds[k][s, :3].sum(1).mean()), 4)
        rows.append(r)
    return rows


def decile_table(q_raw, preds, c, m, key="mlr"):
    d = q_raw[:, :3].sum(1)
    idx = np.minimum((d * 10).astype(int), 9)
    rows = []
    for b in range(10):
        s = m & (idx == b)
        if s.sum() < 20:
            continue
        rows.append([b / 10, int(s.sum()), round(float(d[s].mean()), 4), round(float(preds[key][s, :3].sum(1).mean()), 4),
                     round(float(np.mean(c[s] < 3)), 4)])
    return rows


def change_rate(path, fold_of, mdls):
    """Logged C1w root shortlists (cands stage with search=1 on a game subsample): add the recalibrated minus raw
    expected table change to each shortlisted candidate's root score (table units ~ search units), re-pick against the
    best non-candidate shortlist move. Fold models of each game's held-out fold."""
    R = np.fromfile(path, dtype=np.float64)
    assert R.size % CD_COLS == 0
    R = R.reshape(-1, CD_COLS)
    game = R[:, C_GAME].astype(np.int64)
    att, ply, P = R[:, C_ATT].astype(int), R[:, C_PLY], R[:, C_P:C_P + 12]
    q = raw_q(P, att)
    gx = gbdt_x(P, q, att, ply)
    fold = np.array([fold_of[g] for g in game.tolist()])
    preds = {k: np.full_like(q, np.nan) for k in ("mlr", "gbdt", "iso")}
    for k, mdl in enumerate(mdls):
        te = fold == k
        if te.any():
            pk = mdl.predict(q[te], att[te], ply[te], gx[te])
            for name in preds:
                preds[name][te] = pk[name]
    D4 = class_delta(P, att, np.zeros(len(R)), outcome_map())
    srch = R[:, C_SRCH] == 1
    dkey = game * 100000 + ply.astype(np.int64)
    first = np.unique(dkey, return_index=True)[1]
    out = dict(rows=int(len(R)), games=int(len(np.unique(game))), searched_decisions=int(len(np.unique(dkey[srch]))),
               search_pick_eq_played=round(float(R[first][R[first][:, C_SRCH] == 1][:, C_SAME].mean()), 4),
               shortlisted_share=round(float(np.mean(R[srch, C_IN] == 1)), 4))
    # selection gap inside the subsample: true minus raw danger, reweighted to the chosen rows' raw danger deciles
    c = classes(att, R[:, C_DEF].astype(int))
    dr = q[:, :3].sum(1)
    dbk = np.minimum((dr * 10).astype(int), 9)
    base_m = srch & (R[:, C_CHOSEN] == 1) & (R[:, C_EXPL] == 0)
    for sname, sm in (("chosen", base_m), ("shortlisted_nonchosen", srch & (R[:, C_CHOSEN] == 0) & (R[:, C_IN] == 1)),
                      ("unlisted_nonchosen", srch & (R[:, C_CHOSEN] == 0) & (R[:, C_IN] == 0))):
        g = wt = 0.
        for a in (DIVISION, CORPS, MARSHAL):
            for b in range(10):
                s1, s2 = base_m & (att == a) & (dbk == b), sm & (att == a) & (dbk == b)
                if s1.sum() and s2.sum():
                    g += s1.sum() * (np.mean(c[s2] < 3) - dr[s2].mean()); wt += s1.sum()
        out[f"gap_{sname}"] = dict(n=int(sm.sum()), gap=round(g / wt, 4) if wt else None)
    ks, inv2 = np.unique(dkey[srch], return_inverse=True)
    idx = np.flatnonzero(srch)
    n_dec = len(ks)
    for key in preds:
        shift = ((preds[key] / preds[key].sum(1, keepdims=True) - q) * D4).sum(1)
        best_c = np.full(n_dec, -np.inf)
        arg_new = np.full(n_dec, -1)
        alt = np.full(n_dec, -np.inf)
        played_cand = np.zeros(n_dec, bool)
        played_sc = np.full(n_dec, np.nan)
        chosen_idx = np.full(n_dec, -1)
        islib = np.zeros(n_dec, bool)
        for j, i in zip(inv2, idx):
            alt[j] = R[i, C_ALT] if np.isfinite(R[i, C_ALT]) else -np.inf
            played_cand[j] = R[i, C_PCAND] == 1
            played_sc[j] = R[i, C_PLAYED]
            islib[j] = game[i] % 2 == 0
            if R[i, C_CHOSEN] == 1:
                chosen_idx[j] = i
            if R[i, C_IN] == 1:
                s_new = R[i, C_SC] + shift[i]
                if s_new > best_c[j]:
                    best_c[j], arg_new[j] = s_new, i
        new_is_cand = best_c > alt
        changed = np.where(played_cand, ~new_is_cand | (arg_new != chosen_idx), new_is_cand)
        att_dec = np.where(chosen_idx >= 0, att[np.maximum(chosen_idx, 0)], -1)
        ok = np.isfinite(played_sc)  # played move in the shortlist (search pick == played)
        rk = {}
        for lname, lm in (("library", islib), ("chooser", ~islib)):
            s = ok & lm
            pc = s & played_cand
            rk[lname] = dict(decisions=int(s.sum()), changed=round(float(changed[s].mean()), 4),
                             played_attack=int(pc.sum()),
                             attack_dropped=round(float(np.mean(~new_is_cand[pc])), 4) if pc.any() else None,
                             attack_switched=round(float(np.mean((new_is_cand & (arg_new != chosen_idx))[pc])), 4)
                             if pc.any() else None,
                             attack_added=round(float(np.mean(new_is_cand[s & ~played_cand])), 4),
                             marshal_attack_dropped=round(float(np.mean(~new_is_cand[pc & (att_dec == MARSHAL)])), 4)
                             if (pc & (att_dec == MARSHAL)).any() else None)
        # argmax-only variant (selection-conditional use): shift only the played attack; it is dropped when its
        # adjusted score falls below the best other shortlist move (candidate or not, raw scores)
        second = np.full(n_dec, -np.inf)
        for j, i in zip(inv2, idx):
            if R[i, C_IN] == 1 and R[i, C_CHOSEN] != 1:
                second[j] = max(second[j], R[i, C_SC])
        second = np.maximum(second, alt)
        adj = np.where(chosen_idx >= 0, played_sc + shift[np.maximum(chosen_idx, 0)], np.nan)
        for lname, lm in (("library", islib), ("chooser", ~islib)):
            pc = ok & lm & played_cand & (chosen_idx >= 0)
            margin = played_sc[pc] - second[pc]
            rk[lname]["argmax_only_dropped"] = round(float(np.mean(adj[pc] < second[pc])), 4) if pc.any() else None
            rk[lname]["argmax_only_dropped_marshal"] = round(float(np.mean((adj < second)[pc & (att_dec == MARSHAL)])),
                                                             4) if (pc & (att_dec == MARSHAL)).any() else None
            rk[lname]["argmax_only_change_all_decisions"] = round(float(np.sum(adj[pc] < second[pc]) / max((ok & lm).sum(), 1)), 4)
            rk[lname]["played_margin_median"] = round(float(np.median(margin[np.isfinite(margin)])), 3) if pc.any() else None
            rk[lname]["played_shift_median"] = round(float(np.median(shift[chosen_idx[pc]])), 3) if pc.any() else None
        insl = srch & (R[:, C_IN] == 1)
        rk["mean_shift_units_shortlisted"] = round(float(shift[insl].mean()), 3)
        rk["mean_shift_units_played"] = round(float(shift[srch & (R[:, C_CHOSEN] == 1)].mean()), 3)
        out[key] = rk
    return out


def main(cands, cands_search, events, j1, model, cache_dir, dest):
    R = np.fromfile(cands, dtype=np.float64)
    assert R.size % CD_COLS == 0
    R = R.reshape(-1, CD_COLS)
    E = np.fromfile(events, dtype=np.float64)
    assert E.size % EV_COLS == 0
    E = E.reshape(-1, EV_COLS)
    E = E[np.isin(E[:, E_GAME], np.unique(R[:, C_GAME]))]
    res = dict(rows=int(len(R)), games=int(len(np.unique(R[:, C_GAME]))))

    # ---------- cross-check: chosen candidate rows == VAL1' event rows (same decisions, same belief rows)
    ch = R[:, C_CHOSEN] == 1
    key_r = R[ch, C_GAME].astype(np.int64) * 100000 + R[ch, C_PLY].astype(np.int64)
    key_e = E[:, E_GAME].astype(np.int64) * 100000 + E[:, E_PLY].astype(np.int64)
    oe, orr = np.argsort(key_e, kind="stable"), np.argsort(key_r, kind="stable")
    same_keys = len(key_r) == len(key_e) and np.array_equal(key_r[orr], key_e[oe])
    res["check"] = dict(chosen_rows=int(ch.sum()), events=int(len(E)), same_keys=bool(same_keys))
    if not same_keys:
        print(json.dumps(res, indent=1))
        raise SystemExit("data mismatch: chosen candidate rows differ from VAL1' events")
    Rc = R[ch][orr]
    Es = E[oe]
    res["check"].update(
        p_maxdiff=float(np.max(np.abs(Rc[:, C_P:C_P + 12] - Es[:, E_P:E_P + 12]))),
        def_same=bool(np.array_equal(Rc[:, C_DEF], Es[:, E_DEF])), att_same=bool(np.array_equal(Rc[:, C_ATT], Es[:, E_ATT])),
        code_same=bool(np.array_equal(Rc[:, C_CODE], Es[:, E_CODE])))

    # ---------- arrays
    game = R[:, C_GAME].astype(np.int64)
    att, dfn = R[:, C_ATT].astype(int), R[:, C_DEF].astype(int)
    ply = R[:, C_PLY]
    P = R[:, C_P:C_P + 12]
    c = classes(att, dfn)
    out_ok = np.all((c < 3) == (R[:, C_OUT] != ATT_WINS))
    res["check"]["danger_equals_not_attacker_wins"] = bool(out_ok)
    q = raw_q(P, att)
    lib = game % 2 == 0
    code = R[:, C_CODE].astype(int)
    expl = R[:, C_EXPL] == 1
    c1w_seat = code != 1
    fitset = ch & c1w_seat & ~expl
    nonch = ~ch & c1w_seat & ~expl
    gx = gbdt_x(P, q, att, ply)
    res["sets"] = dict(fit_chosen=int(fitset.sum()), fit_library=int((fitset & lib).sum()),
                       nonchosen=int(nonch.sum()), nonchosen_shortlisted=int((nonch & (R[:, C_IN] == 1)).sum()),
                       explored_attacks=int((ch & expl).sum()), hv5_chosen=int((ch & ~c1w_seat).sum()))

    # ---------- empirical per-class values (final score minus pre-attack C1w probability; VAL1' (c) style)
    us, them, _ = lr1.load(j1)
    w_rows = (us[:, lr1.C_RES].astype(np.float64) + 1) / 2
    r = lr1.c1w_r(us, them, model, Path(cache_dir) / "c1w_r.npy")
    one, hand = np.ones(len(w_rows)), us[:, lr1.HAND].astype(np.float64) / 10
    beta, _ = lr1.hv2fit.logistic(np.c_[one, hand, r], w_rows)
    logit_rows = np.c_[one, hand, r] @ beta
    key_rows = us[:, lr1.C_GAME].astype(np.int64) * 100000 + us[:, lr1.C_PLY2].astype(np.int64)
    order = np.argsort(key_rows)
    key_all = game * 100000 + ply.astype(np.int64)
    pos = order[np.searchsorted(key_rows, key_all, sorter=order)]
    assert np.array_equal(key_rows[pos], key_all), "candidate decision without its j1 row"
    assert np.array_equal(us[pos, lr1.C_TEAM].astype(int), R[:, C_TEAM].astype(int)), "row team mismatch"
    y_score = (R[:, C_RES] + 1) / 2
    resid = y_score - sig(logit_rows[pos])

    # ---------- folds by game; models fitted on chosen rows of training games only
    rng = np.random.default_rng(SEED)
    ug = np.unique(game)
    fold_of = dict(zip(ug.tolist(), rng.permutation(len(ug)) % 5))
    fold = np.array([fold_of[g] for g in game.tolist()])
    preds = {k: np.full_like(q, np.nan) for k in MODELS}
    mdls = []
    emp = np.zeros((len(R), 4))  # per-class empirical values from training folds, by attacker rank
    for k in range(5):
        tr = fitset & (fold != k)
        te = fold == k
        mdl = Recal(q[tr], c[tr], att[tr], ply[tr], gx[tr])
        mdls.append(mdl)
        pk = mdl.predict(q[te], att[te], ply[te], gx[te])
        for name in MODELS:
            preds[name][te] = pk[name]
        for a, _ in ATTS:
            v = np.array([resid[tr & (att == a) & (c == cc)].mean() for cc in range(4)])
            emp[te & (att == a)] = v
    for name in MODELS:
        assert not np.isnan(preds[name]).any()
    preds = {k: v / v.sum(1, keepdims=True) for k, v in preds.items()}

    # ---------- (1)(2) held-out danger metrics, chosen attacks, library / chooser, per attacker
    met = {}
    for lname, lm in (("library", lib), ("chooser", ~lib)):
        met[lname] = {"all": danger_metrics(q, preds, c, fitset & lm)}
        for a, an in ATTS:
            met[lname][an] = danger_metrics(q, preds, c, fitset & lm & (att == a))
    res["chosen_metrics"] = met

    # game-clustered bootstrap of the library gate numbers (relative log-loss gain, ECE ratio) for mlr and gbdt
    gl = fitset & lib
    yl = (c[gl] < 3).astype(float)
    gidx, inv = np.unique(game[gl], return_inverse=True)
    lraw = ll_bin(q[gl, :3].sum(1), yl)
    lm_ = {k: ll_bin(np.clip(preds[k][gl, :3].sum(1), EPS, 1 - EPS), yl) for k in MODELS}
    draws = {k: [] for k in MODELS}
    brng = np.random.default_rng(SEED + 1)
    for _ in range(REPS):
        cnt = np.bincount(brng.integers(0, len(gidx), len(gidx)), minlength=len(gidx)).astype(float)[inv]
        base = (cnt * lraw).sum()
        for k in MODELS:
            draws[k].append(1 - (cnt * lm_[k]).sum() / base)
    res["library_ll_gain_se"] = {k: round(float(np.std(v)), 4) for k, v in draws.items()}

    tabs = {}
    for lname, lm in (("library", lib), ("chooser", ~lib)):
        tabs[lname] = {an: bucket_table(q, preds, c, fitset & lm & (att == a)) for a, an in ATTS}
        tabs[lname]["deciles_mlr"] = decile_table(q, preds, c, fitset & lm, "mlr")
        tabs[lname]["deciles_gbdt"] = decile_table(q, preds, c, fitset & lm, "gbdt")
    res["chosen_buckets"] = tabs

    # ---------- sign flips of the expected outcome (table units; empirical per-class values)
    flagrev = np.zeros(len(R))  # own flag revealed is not in the candidate rows; marshal exposure counted always
    D4 = class_delta(P, att, flagrev, outcome_map())
    e_raw_t = (q * D4).sum(1)
    e_raw_e = (q * emp).sum(1)
    flips = {}
    ph = np.digitize(ply, PHASE_EDGES)
    for key in ("mlr", "gbdt", "iso"):
        e_rec_t = (preds[key] * D4).sum(1)
        e_rec_e = (preds[key] * emp).sum(1)
        fk = {}
        for lname, lm in (("library", lib), ("chooser", ~lib)):
            for a, an in ATTS:
                for p_, pn in enumerate(("<40", "40-99", "100+")):
                    s = fitset & lm & (att == a) & (ph == p_)
                    if s.sum() < 30:
                        continue
                    fk[f"{lname}:{an}:{pn}"] = [
                        int(s.sum()),
                        round(float(np.mean(e_raw_t[s] > 0)), 4),
                        round(float(np.mean((e_raw_t[s] > 0) & (e_rec_t[s] < 0))), 4),
                        round(float(np.mean(e_raw_e[s] > 0)), 4),
                        round(float(np.mean((e_raw_e[s] > 0) & (e_rec_e[s] < 0))), 4),
                        round(float(np.mean(e_rec_t[s] - e_raw_t[s])), 3)]
        flips[key] = fk
    res["sign_flips"] = dict(cols="[n, share raw table>0, share raw table>0 & recal<0, share raw emp>0, "
                                  "share raw emp>0 & recal<0, mean shift of table expectation (units)]", **flips)
    res["emp_values_full"] = {an: [round(float(resid[fitset & (att == a) & (c == cc)].mean()), 4) for cc in range(4)]
                              for a, an in ATTS}

    # ---------- (3) selection: non-chosen candidates, same raw danger buckets
    sel = {}
    dr = q[:, :3].sum(1)
    dbk = np.minimum((dr * 10).astype(int), 9)
    pbb = np.digitize(q[:, 0], PB_EDGES)
    inlist = R[:, C_IN] == 1
    for lname, lm in (("library", lib), ("chooser", ~lib)):
        for a, an in ATTS:
            base_m = fitset & lm & (att == a)
            out = {}
            for sname, sm in (("nonchosen", nonch & lm & (att == a)),
                              ("nonchosen_shortlisted", nonch & lm & (att == a) & inlist),
                              ("explored_chosen", ch & expl & lm & (att == a))):
                if sm.sum() < 50:
                    continue
                # gap = true danger - raw danger; reweight the comparison set to the chosen set's raw danger deciles
                gap_ch, gap_nc, w_tot = 0., 0., 0.
                corr_ch, corr_nc = 0., 0.
                for b in range(10):
                    s1, s2 = base_m & (dbk == b), sm & (dbk == b)
                    if s1.sum() == 0 or s2.sum() == 0:
                        continue
                    w = s1.sum()
                    gap_ch += w * (np.mean(c[s1] < 3) - dr[s1].mean())
                    gap_nc += w * (np.mean(c[s2] < 3) - dr[s2].mean())
                    corr_ch += w * (preds["mlr"][s1, :3].sum(1).mean() - dr[s1].mean())
                    corr_nc += w * (preds["mlr"][s2, :3].sum(1).mean() - dr[s2].mean())
                    w_tot += w
                hi1, hi2 = base_m & (pbb == 3), sm & (pbb == 3)
                out[sname] = dict(
                    n=int(sm.sum()), cover=round(w_tot / max(base_m.sum(), 1), 3),
                    gap_chosen=round(gap_ch / w_tot, 4), gap_set=round(gap_nc / w_tot, 4),
                    ratio=round((gap_nc / w_tot) / (gap_ch / w_tot), 3) if gap_ch else None,
                    corr_mlr_chosen=round(corr_ch / w_tot, 4), corr_mlr_set=round(corr_nc / w_tot, 4),
                    pbomb15_n=int(hi2.sum()),
                    pbomb15_belief_true_set=[round(float(q[hi2, 0].mean()), 4), round(float(np.mean(c[hi2] == 0)), 4)]
                    if hi2.any() else None,
                    pbomb15_belief_true_chosen=[round(float(q[hi1, 0].mean()), 4), round(float(np.mean(c[hi1] == 0)), 4)]
                    if hi1.any() else None,
                    metrics=danger_metrics(q, preds, c, sm))
            sel[f"{lname}:{an}"] = out
    res["selection"] = sel
    # pooled over attackers (library and chooser) for the gate
    for lname, lm in (("library", lib), ("chooser", ~lib)):
        for sname, sm0 in (("nonchosen", nonch), ("nonchosen_shortlisted", nonch & inlist)):
            gap_ch = gap_nc = w_tot = 0.
            for a, _ in ATTS:
                for b in range(10):
                    s1 = fitset & lm & (att == a) & (dbk == b)
                    s2 = sm0 & lm & (att == a) & (dbk == b)
                    if s1.sum() == 0 or s2.sum() == 0:
                        continue
                    w = s1.sum()
                    gap_ch += w * (np.mean(c[s1] < 3) - dr[s1].mean())
                    gap_nc += w * (np.mean(c[s2] < 3) - dr[s2].mean())
                    w_tot += w
            if w_tot == 0:
                continue
            res.setdefault("selection_pooled", {})[f"{lname}:{sname}"] = dict(
                gap_chosen=round(gap_ch / w_tot, 4), gap_set=round(gap_nc / w_tot, 4),
                ratio=round(gap_nc / gap_ch, 3), metrics=danger_metrics(q, preds, c, sm0 & lm))

    # ---------- deployment sketch: first-order root change rate on logged shortlists (search subsample file)
    if cands_search != "-":
        res["change_rate_first_order"] = change_rate(cands_search, fold_of, mdls)

    txt = json.dumps(res, indent=1)
    print(txt)
    Path(dest).write_text(txt + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])

"""WDL1 (BACKLOG): three-way win/draw/loss leaf model, offline only, zero new games. Aggregates only.

  fit.py <j1.f32> <j0.f32> <out.json>

Rows: tests/fw1/arena.cpp extract (55 columns; pairs us/them). Model: LightGBM multiclass (W/D/L for the row's team)
on the 37 HV2 features, trained on both perspectives (them rows with W and L swapped), 5-fold OOF by game on j1
(HV2 fold seed) with all j0 rows added to every training fold (as A37 in tests/fw1/gate.py). Antisymmetric score
for the side to move: s = 0.5*((W_us + D_us/2) + (L_them + D_them/2)). Compared with C1w (c1w-s1, fixed) and with
A37 (same data, binary form S) on the same rows by HV2's win logistic (tests/c1w/fit.py score(): win ~ 1 + hand/10 + r,
here r = logit(s)), by phase, and on draw recognition (AUC of P(draw) for draw vs decisive games, rows after ply 100).
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gate = load_module("fw1gate", HERE.parent / "fw1" / "gate.py")   # load(), c1w_r(), oof() (A37), helpers
c1wfit, fit2, hv2fit = gate.c1wfit, gate.fit2, gate.hv2fit
F37 = gate.F37
PARAMS = dict(objective="multiclass", num_class=3, learning_rate=0.05, num_leaves=31, min_data_in_leaf=200,
              feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10.0, verbose=-1, seed=7,
              num_threads=8, deterministic=True)
ROUNDS = 400


def classes(w):
    """win label 1 / 0.5 / 0 -> class 0 W, 1 D, 2 L."""
    return np.where(w == 1, 0, np.where(w == .5, 1, 2))


def train(us, them, w):
    import lightgbm as lgb
    x = np.r_[us, them]
    y = np.r_[classes(w), classes(1 - w)]
    return lgb.train(PARAMS, lgb.Dataset(x, label=y), num_boost_round=ROUNDS)


def score_s(m, us, them):
    pu, pt = m.predict(us), m.predict(them)
    s = .5 * ((pu[:, 0] + .5 * pu[:, 1]) + (pt[:, 2] + .5 * pt[:, 1]))
    draw = .5 * (pu[:, 1] + pt[:, 1])
    return np.clip(s, 1e-6, 1 - 1e-6), draw


def auc(pos, neg):
    x = np.r_[pos, neg]
    r = x.argsort().argsort().astype(np.float64) + 1
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def main(j1, j0, out):
    d, extra = gate.load(j1), gate.load(j0)
    pf = hv2fit.folds(d["game"])
    us, them, w, pg = d["us"][:, :F37], d["them"][:, :F37], d["w"], d["game"]
    ply = d["us"][:, 32]
    s, draw = np.zeros(len(w)), np.zeros(len(w))
    for k in range(5):
        tr, te = pf != k, pf == k
        m = train(np.r_[us[tr], extra["us"][:, :F37]], np.r_[them[tr], extra["them"][:, :F37]], np.r_[w[tr], extra["w"]])
        s[te], draw[te] = score_s(m, us[te], them[te])
        print("fold", k, flush=True)
    r_wdl = np.log(s / (1 - s))
    base = c1wfit.score(gate.c1w_r(d), d["us"], w, pf)
    new = c1wfit.score(r_wdl, d["us"], w, pf)
    phases = {"<40": ply < 40, "40-99": (ply >= 40) & (ply < 100), "100-179": (ply >= 100) & (ply < 180), "180+": ply >= 180}
    rep = dict(rows=j1, rows_sha256=hashlib.sha256(Path(j1).read_bytes()).hexdigest(), pairs=int(len(w)),
               games=int(len(np.unique(pg))), params=dict(PARAMS, rounds=ROUNDS),
               c1w=dict(win_xent=round(base["ce"], 5)), wdl=dict(win_xent=round(new["ce"], 5), lambda_cal=round(new["lam"], 3)),
               vs_c1w=fit2.bootstrap_gain(base["loss"], new["loss"], pg),
               strict_vs_c1w=fit2.bootstrap_gain(base["loss_strict"], new["loss_strict"], pg),
               by_phase={k: fit2.bootstrap_gain(base["loss"][m], new["loss"][m], pg[m]) for k, m in phases.items()})
    late = ply >= 100
    game_draw = {}
    for g, ww in zip(pg, w):
        game_draw[g] = ww == .5
    isdraw = np.array([game_draw[g] for g in pg])
    rep["draw_auc_after_100"] = round(auc(draw[late & isdraw], draw[late & ~isdraw]), 4)
    # C1w has no draw head; its closest proxy is closeness of its calibrated score to 0.5
    c1w_p = fit2.sigmoid(np.c_[np.ones(len(w)), d["us"][:, gate.HAND].astype(np.float64) / 10, gate.c1w_r(d)] @ np.array(base["beta"]))
    prox = -np.abs(c1w_p - .5)
    rep["c1w_draw_proxy_auc_after_100"] = round(auc(prox[late & isdraw], prox[late & ~isdraw]), 4)
    a37 = json.loads(Path("D:/junqi-lab/build/fw1/gate.json").read_text())["A37"]["vs_c1w"]
    rep["a37_vs_c1w_same_rows (P11)"] = a37
    rep["decision"] = dict(gain_pct=rep["vs_c1w"]["gain_pct"], vs_a37_pct=round(rep["vs_c1w"]["gain_pct"] - a37["gain_pct"], 3),
                           draw_auc=rep["draw_auc_after_100"], draw_proxy_auc=rep["c1w_draw_proxy_auc_after_100"])
    print(json.dumps(rep["decision"]), flush=True)
    Path(out).write_text(json.dumps(rep, indent=1) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])

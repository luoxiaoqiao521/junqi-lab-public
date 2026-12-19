"""C1w offline: a direct win GBDT on HV2's 37 features (side-to-move rows, both sides + hand) turned into a leaf
term r that replaces g(them) - g(us). Aggregates only; rows stay local. Run with build/venv-train python from the
worktree root (data junction).

  fit.py gate <aligned.f32> <v1.model> <out.json>
      5-fold OOF by game (HV2 fold seed). Forms O and S (tests/c1w/prereg.json), the ceiling reproduction,
      v1 on the same rows, HV2 win logistic (in-sample 3 params, as C1) and a strict cross-fitted variant,
      game bootstrap of the gains, lambda_cal.
  fit.py export <aligned.f32> <form> <name> <out.json>
      final fit on all rows -> data/derived/hv2/<name>.model (HV2 tree format) + the leaf constants.
  fit.py parity <name> <form> <b_hand> <a_hand> <rows.f32> <pairs> <cpp_r.f64>
      r from the exported model (Python reader) on the first <pairs> row pairs vs the C++ values.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "c1"))
import fit2  # noqa: E402
import ceiling  # noqa: E402

hv2fit = fit2.hv2fit
HAND = fit2.HAND
PARAMS = dict(leaves=31, rounds=400, min_leaf=200)  # = tests/c1/ceiling.py direct win GBDT


def direct(x, y):
    return ceiling.gbdt(x, y, PARAMS["leaves"], PARAMS["rounds"], PARAMS["min_leaf"])


def raw(model, x):
    return np.clip(model.predict(x, raw_score=True), -12, 12)


def hand_fit(us, w):
    """Hand-only logistic on side-to-move rows: logit = a + b * hand/10."""
    one = np.ones(len(us))
    b, _ = hv2fit.logistic(np.c_[one, us[:, HAND].astype(np.float64) / 10], w)
    return float(b[0]), float(b[1])


def leaf_r(form, model, us, them, a, b):
    h = us[:, HAND].astype(np.float64) / 10
    if form == "O":
        return raw(model, us) - (a + b * h)
    return .5 * (raw(model, us) - raw(model, them)) - b * h


def train(form, us, them, w):
    if form == "O":
        return direct(us, w)
    return direct(np.r_[us, them], np.r_[w, 1 - w])


def score(r, us, w, pf):
    """HV2 win logistic win ~ 1 + hand/10 + r: in-sample (C1 convention) and cross-fitted by fold."""
    one = np.ones(len(r))
    cols = np.c_[one, us[:, HAND].astype(np.float64) / 10, r]
    beta, ce = hv2fit.logistic(cols, w)
    loss = fit2.row_loss(fit2.sigmoid(cols @ beta), w)
    strict = np.zeros(len(r))
    for k in range(5):
        bk, _ = hv2fit.logistic(cols[pf != k], w[pf != k])
        strict[pf == k] = fit2.sigmoid(cols[pf == k] @ bk)
    return dict(ce=ce, lam=float(beta[2] / (beta[1] / 10)), beta=[float(v) for v in beta], loss=loss,
                loss_strict=fit2.row_loss(strict, w))


def gate(src, v1, out):
    x, risk, win, game = fit2.load(src)
    fold = hv2fit.folds(game)
    us, them, w, pf, pg = x[0::2], x[1::2], win[0::2], fold[0::2], game[0::2]
    assert np.array_equal(game[0::2], game[1::2])
    v1p = fit2.sigmoid(fit2.read_model(v1)(x))
    wv = fit2.win_terms(v1p, x, win)
    # v1 strict (cross-fitted logistic) for the strict comparison
    v1r = v1p[1::2] - v1p[0::2]
    v1s = score(v1r, us, w, pf)
    rep = dict(source=src, sha256=hashlib.sha256(Path(src).read_bytes()).hexdigest(), games=int(len(np.unique(game))),
               pairs=int(len(us)), params=PARAMS, hand=round(wv["ce_hand"], 5),
               v1=dict(win_xent=round(wv["ce_both"], 5), lambda_cal=round(wv["lam"], 3),
                       over_hand=fit2.bootstrap_gain(wv["loss_hand"], wv["loss_both"], pg),
                       strict_win_xent=round(float(v1s["loss_strict"].mean()), 5)))
    print("v1", json.dumps(rep["v1"]), flush=True)
    for form in ("O", "S"):
        r = np.zeros(len(us))
        p_direct = np.zeros(len(us))
        hands = []
        for k in range(5):
            tr, te = pf != k, pf == k
            a, b = hand_fit(us[tr], w[tr])
            hands.append([a, b])
            m = train(form, us[tr], them[tr], w[tr])
            r[te] = leaf_r(form, m, us[te], them[te], a, b)
            if form == "O":
                p_direct[te] = m.predict(us[te])
        s = score(r, us, w, pf)
        row = dict(win_xent=round(s["ce"], 5), lambda_cal=round(s["lam"], 4), beta=s["beta"], hand_fold=hands,
                   vs_v1=fit2.bootstrap_gain(wv["loss_both"], s["loss"], pg),
                   over_hand=fit2.bootstrap_gain(wv["loss_hand"], s["loss"], pg),
                   strict_vs_v1=fit2.bootstrap_gain(v1s["loss_strict"], s["loss_strict"], pg),
                   strict_win_xent=round(float(s["loss_strict"].mean()), 5),
                   r_sd=round(float(r.std()), 4))
        if form == "O":
            row["ceiling_reproduction_win_xent"] = round(float(fit2.row_loss(p_direct, w).mean()), 5)
        rep["form_" + form] = row
        print(form, json.dumps(row), flush=True)
    Path(out).write_text(json.dumps(rep, indent=1) + "\n")


def export(src, form, name, out):
    x, risk, win, game = fit2.load(src)
    us, them, w = x[0::2], x[1::2], win[0::2]
    a, b = hand_fit(us, w)
    m = train(form, us, them, w)
    path = hv2fit.export("gbdt", m, name)
    r = leaf_r(form, m, us, them, a, b)
    mine = fit2.read_model(path)
    r2 = (mine(us) - (a + b * us[:, HAND].astype(np.float64) / 10)) if form == "O" else \
        .5 * (mine(us) - mine(them)) - b * us[:, HAND].astype(np.float64) / 10
    rep = dict(model=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(), form=form,
               a_hand=a, b_hand=b, rows=int(len(us)), reader_vs_lightgbm_max=float(np.max(np.abs(r - r2))))
    Path(out).write_text(json.dumps(rep, indent=1) + "\n")
    print(json.dumps(rep))


def parity(name, form, b_hand, a_hand, src, pairs, cpp):
    x, _, _, _ = fit2.load(src)
    n = int(pairs)
    us, them = x[0:2 * n:2], x[1:2 * n:2]
    m = fit2.read_model(f"data/derived/hv2/{name}.model")
    h = us[:, HAND].astype(np.float64) / 10
    r = (m(us) - (float(a_hand) + float(b_hand) * h)) if form == "O" else .5 * (m(us) - m(them)) - float(b_hand) * h
    c = np.fromfile(cpp, dtype="<f8")
    assert len(c) == n, (len(c), n)
    d = np.abs(r - c)
    print(json.dumps(dict(pairs=n, max_abs_diff=float(d.max()), mean_abs_r=float(np.abs(r).mean()),
                          source=src)))


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    {"gate": gate, "export": export, "parity": parity}[cmd](*args)

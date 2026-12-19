"""C1: refit the HV2 flag-risk term on more data with HV2's preregistered recipe (tests/hv2/fit.py).
Aggregate metrics only. Run with build/venv-train python from the repository root (data junction).

  fit2.py sanity <f1.f32> <v1.model>             OOF on the original rows + bit-exact refit of the v1 model
  fit2.py gate <aligned.f32> <v1.model> <out.json> [--h1 hv1root.f32] [--train-extra other.f32]
                                                 5-fold OOF by game (gbdt and mlp), v1 on the same rows,
                                                 game-bootstrap of the win cross-entropy gain, learning curve
  fit2.py export <rows.f32> <kind> <name>        final fit on all rows, write data/derived/hv2/<name>.model
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hv2"))
import fit as hv2fit  # noqa: E402  (the preregistered HV2 recipe; reused, not copied)

F, COLS, GAMMA = hv2fit.F, hv2fit.COLS, 0.93
HAND = 2 * 16 + 3


def load(path):
    return hv2fit.load(path, GAMMA)


def read_model(path):
    """Python reader of the HV2 .model format (value.h); returns a predict(x)->logit function."""
    b = Path(path).read_bytes()
    magic, kind, cols = struct.unpack_from("<iii", b, 0)
    assert magic == 0x56325648 and cols == F
    off = 12
    if kind == 1:
        trees, count = struct.unpack_from("<ii", b, off); off += 8
        roots = np.array(struct.unpack_from(f"<{trees}i", b, off)); off += 4 * trees
        nodes = np.frombuffer(b, dtype=np.dtype([("f", "<i4"), ("l", "<i4"), ("r", "<i4"), ("v", "<f8")]),
                              count=count, offset=off); off += 20 * count
        bias, = struct.unpack_from("<d", b, off); off += 8
        assert off == len(b)
        feat, left, right, val = (nodes["f"].astype(np.int64), nodes["l"].astype(np.int64),
                                  nodes["r"].astype(np.int64), nodes["v"].astype(np.float64))

        def logit(x):
            total = np.full(len(x), bias)
            rows = np.arange(len(x))
            for r in roots:
                at = np.full(len(x), r)
                while True:
                    f = feat[at]
                    inner = f >= 0
                    if not inner.any():
                        break
                    xi = x[rows[inner], f[inner]].astype(np.float64)
                    at[inner] = np.where(xi <= val[at[inner]], left[at[inner]], right[at[inner]])
                total += val[at]
            return np.clip(total, -12, 12)
        return logit
    hidden, = struct.unpack_from("<i", b, off); off += 4
    arr = np.frombuffer(b, dtype="<f8", offset=off)
    m, s = arr[:F], arr[F:2 * F]; o = 2 * F
    w1 = arr[o:o + hidden * F].reshape(hidden, F); o += hidden * F
    b1 = arr[o:o + hidden]; o += hidden
    w2 = arr[o:o + hidden]; o += hidden
    b2, bias = arr[o], arr[o + 1]
    assert o + 2 == len(arr)
    return lambda x: np.clip(np.tanh(((x - m) / s) @ w1.T + b1) @ w2 + b2 + bias, -12, 12)


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def win_terms(risk_pred, x, win):
    """HV2's win logistic: win ~ 1 + hand/10 + (g(them) - g(us)); rows come in (us, them) pairs."""
    us, them = risk_pred[0::2], risk_pred[1::2]
    hand = x[0::2, HAND].astype(np.float64) / 10
    w = win[0::2]
    one = np.ones_like(hand)
    b_hand, ce_hand = hv2fit.logistic(np.c_[one, hand], w)
    b_both, ce_both = hv2fit.logistic(np.c_[one, hand, them - us], w)
    p_both = sigmoid(np.c_[one, hand, them - us] @ b_both)
    p_hand = sigmoid(np.c_[one, hand] @ b_hand)
    return dict(ce_hand=ce_hand, ce_both=ce_both, lam=float(b_both[2] / (b_both[1] / 10)),
                beta_risk=float(b_both[2]), loss_both=row_loss(p_both, w), loss_hand=row_loss(p_hand, w))


def row_loss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def fit_kind(kind, x, y):
    return hv2fit.fit_gbdt(x, y) if kind == "gbdt" else hv2fit.fit_mlp(x, y)


def oof(kind, x, risk, fold, train_mask=None, extra=None, x_train=None):
    """Out-of-fold risk predictions on `x`; training features may come from a row-aligned file `x_train`
    (recipe B: HV1-root features of the same rows); `train_mask` restricts training rows (learning curve);
    `extra` = (x, risk) rows from disjoint games added to every training fold."""
    xs = x if x_train is None else x_train
    out = np.zeros(len(x))
    for k in range(5):
        tr = fold != k
        if train_mask is not None:
            tr &= train_mask
        xt, yt = xs[tr], risk[tr]
        if extra is not None:
            xt, yt = np.r_[xt, extra[0]], np.r_[yt, extra[1]]
        out[fold == k] = hv2fit.predict(kind, fit_kind(kind, xt, yt), x[fold == k])
    return out


def bootstrap_gain(base_loss, new_loss, game_of_pair, reps=2000, seed=20261217):
    """Relative win cross-entropy gain (base - new)/base with a game-cluster bootstrap (P25)."""
    ids, inv = np.unique(game_of_pair, return_inverse=True)
    sb = np.bincount(inv, base_loss); sn = np.bincount(inv, new_loss); cnt = np.bincount(inv)
    rng = np.random.default_rng(seed)
    gains = []
    for _ in range(reps):
        w = np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))
        b, n = (w * sb).sum(), (w * sn).sum()
        gains.append((b - n) / b)
    gains = np.array(gains)
    point = (sb.sum() - sn.sum()) / sb.sum()
    return dict(gain_pct=round(100 * point, 3), se_pct=round(100 * gains.std(), 3),
                lo95_pct=round(100 * np.quantile(gains, .05), 3), games=int(len(ids)), pairs=int(cnt.sum()))


def sanity(src, v1):
    x, risk, win, game = load(src)
    fold = hv2fit.folds(game)
    rep = dict(rows=len(x), games=int(len(np.unique(game))))
    for kind in ("gbdt", "mlp"):
        p = oof(kind, x, risk, fold)
        w = win_terms(p, x, win)
        rep[kind] = dict(risk_xent_oof=round(hv2fit.xent(p, risk), 5), win_xent_hand=round(w["ce_hand"], 5),
                         win_xent_both=round(w["ce_both"], 5),
                         gain_pct=round(100 * (w["ce_hand"] - w["ce_both"]) / w["ce_hand"], 2),
                         lambda_cal=round(w["lam"], 3))
    final = hv2fit.fit_gbdt(x, risk)
    mine = final.predict(x, raw_score=True)
    theirs = read_model(v1)(x)
    rep["refit_vs_v1_max_logit_diff"] = float(np.max(np.abs(np.clip(mine, -12, 12) - theirs)))
    print(json.dumps(rep))


def gate(src, v1, out, h1_src=None, extra_src=None):
    """Gate rows = aligned `src`. Recipe A trains on `src` (OOF); recipe B trains on the row-aligned HV1-root
    file `h1_src` (+ disjoint `extra_src` games) and is scored on the same aligned rows."""
    x, risk, win, game = load(src)
    fold = hv2fit.folds(game)
    pair_game = game[0::2]
    rep = dict(rows=len(x), games=int(len(np.unique(game))), source=src)
    v1p = sigmoid(read_model(v1)(x))
    wv = win_terms(v1p, x, win)
    rep["v1"] = dict(risk_xent=round(hv2fit.xent(v1p, risk), 5), win_xent_hand=round(wv["ce_hand"], 5),
                     win_xent_both=round(wv["ce_both"], 5),
                     gain_over_hand=bootstrap_gain(wv["loss_hand"], wv["loss_both"], pair_game),
                     lambda_cal=round(wv["lam"], 3))
    rep["constant_risk_xent"] = round(hv2fit.xent(np.full(len(x), risk.mean()), risk), 5)
    print("v1", json.dumps(rep["v1"]), flush=True)
    xh = extra = None
    if h1_src:
        xh, rh, _, gh = load(h1_src)
        assert np.array_equal(gh, game) and np.array_equal(rh, risk), "HV1-root rows not aligned with gate rows"
    if extra_src:
        ex, er, _, eg = load(extra_src)
        assert not set(np.unique(eg)) & set(np.unique(game)), "extra rows share games with gate rows"
        extra = (ex, er)
        rep["extra"] = dict(source=extra_src, rows=len(ex), games=int(len(np.unique(eg))))
    ids = np.unique(game)
    order = np.random.default_rng(7).permutation(ids)
    rank = dict(zip(order, range(len(order))))
    grank = np.array([rank[g] for g in game])
    # (label, kind, recipe, training games per fold or "all", extra games)
    runs = [("A-gbdt-500", "gbdt", "A", 500, False), ("A-gbdt-2000", "gbdt", "A", 2000, False),
            ("A-gbdt-all", "gbdt", "A", "all", False), ("A-mlp-all", "mlp", "A", "all", False)]
    if xh is not None:
        runs += [("B-gbdt-all", "gbdt", "B", "all", False)]
        if extra is not None:
            runs += [("B-gbdt-all+extra", "gbdt", "B", "all", True), ("B-mlp-all+extra", "mlp", "B", "all", True)]
    for label, kind, recipe, n, use_extra in runs:
        if n != "all" and n >= 0.8 * len(ids):
            continue
        mask = None if n == "all" else grank < int(n / 0.8)  # ~n training games per fold
        p = oof(kind, x, risk, fold, mask, extra if use_extra else None, xh if recipe == "B" else None)
        w = win_terms(p, x, win)
        rep[label] = dict(train_games=int(0.8 * len(ids)) if n == "all" else n,
                          extra_games=rep["extra"]["games"] if use_extra else 0,
                          risk_xent_oof=round(hv2fit.xent(p, risk), 5), win_xent_both=round(w["ce_both"], 5),
                          lambda_cal=round(w["lam"], 3),
                          vs_v1=bootstrap_gain(wv["loss_both"], w["loss_both"], pair_game),
                          gain_over_hand=bootstrap_gain(w["loss_hand"], w["loss_both"], pair_game))
        print(label, json.dumps(rep[label]), flush=True)
    Path(out).write_text(json.dumps(rep, indent=1) + "\n")


def export(src, kind, name, extra_src=None):
    x, risk, win, game = load(src)
    if extra_src:
        ex, er, _, _ = load(extra_src)
        x, risk = np.r_[x, ex], np.r_[risk, er]
    model = fit_kind(kind, x, risk)
    path = hv2fit.export(kind, model, name)
    import hashlib
    print(json.dumps(dict(model=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(), rows=len(x))))


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    extra = h1 = None
    if "--h1" in args:
        i = args.index("--h1")
        h1 = args[i + 1]
        del args[i:i + 2]
    if "--train-extra" in args:
        i = args.index("--train-extra")
        extra = args[i + 1]
        del args[i:i + 2]
    if cmd == "sanity":
        sanity(*args)
    elif cmd == "gate":
        gate(*args, h1_src=h1, extra_src=extra)
    elif cmd == "export":
        export(*args, extra_src=extra)
    else:
        raise SystemExit(__doc__)

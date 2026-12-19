"""C1 diagnosis (not a gate): how much outcome information do HV2's 37 features hold beyond the hand evaluation,
and does a bigger flag-risk head on the same features help? Aggregates only.
  (1) win ceiling: GBDT predicting the game result directly from the side-to-move row (both sides + hand), OOF by game;
  (2) bigger risk head: GBDT 63 leaves / 600 rounds / min leaf 100 on the flag-risk target, scored with HV2's win logistic.
Usage: ceiling.py <aligned.f32> <v1.model> <out.json>"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit2  # noqa: E402
hv2fit = fit2.hv2fit


def gbdt(x, y, leaves, rounds, min_leaf):
    import lightgbm as lgb
    params = dict(objective="cross_entropy", learning_rate=0.05, num_leaves=leaves, min_data_in_leaf=min_leaf,
                  feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10.0,
                  verbose=-1, seed=7, num_threads=8, deterministic=True)
    return lgb.train(params, lgb.Dataset(x, label=y), num_boost_round=rounds)


def main(src, v1, out):
    x, risk, win, game = fit2.load(src)
    fold = hv2fit.folds(game)
    pg, w = game[0::2], win[0::2]
    v1p = fit2.sigmoid(fit2.read_model(v1)(x))
    wv = fit2.win_terms(v1p, x, win)
    rep = dict(source=src, games=int(len(np.unique(game))), hand=round(wv["ce_hand"], 5), v1=round(wv["ce_both"], 5))
    # (1) direct win model on both perspectives
    z = x[0::2]  # the other perspective holds the same two sides swapped
    pf = fold[0::2]
    p = np.zeros(len(z))
    for k in range(5):
        m = gbdt(z[pf != k], w[pf != k], 31, 400, 200)
        p[pf == k] = m.predict(z[pf == k])
    loss = fit2.row_loss(p, w)
    rep["win_direct"] = dict(win_xent=round(float(loss.mean()), 5),
                             vs_hand=fit2.bootstrap_gain(wv["loss_hand"], loss, pg),
                             vs_v1=fit2.bootstrap_gain(wv["loss_both"], loss, pg))
    print(json.dumps(rep), flush=True)
    # (2) bigger flag-risk head
    q = np.zeros(len(x))
    for k in range(5):
        m = gbdt(x[fold != k], risk[fold != k], 63, 600, 100)
        q[fold == k] = m.predict(x[fold == k])
    wb = fit2.win_terms(q, x, win)
    rep["risk_big"] = dict(risk_xent_oof=round(hv2fit.xent(q, risk), 5), win_xent=round(wb["ce_both"], 5),
                           lambda_cal=round(wb["lam"], 3),
                           vs_v1=fit2.bootstrap_gain(wv["loss_both"], wb["loss_both"], pg),
                           gain_over_hand=fit2.bootstrap_gain(wb["loss_hand"], wb["loss_both"], pg))
    Path(out).write_text(json.dumps(rep, indent=1) + "\n")
    print(json.dumps(rep), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])

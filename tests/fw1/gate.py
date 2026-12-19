"""Flywheel r1 offline gate (prereg tests/fw1/prereg.json): C1w (c1w-s1, fixed) vs refits on HV8 self-play rows.
Aggregates only; rows stay local. Run with build/venv-train python from the worktree root (data junction).

  gate.py gate <j1.f32> <j0.f32> <out.json>
      Gate rows = j1 (HV8 self-play, tests/fw1/arena.cpp extract, 55 columns). 5-fold OOF by game (HV2 fold seed).
      Candidates, all form S (tests/c1w/fit.py): A37 (37 features) and V2 (37 + 10 per-seat), each trained on
      the j1 training folds + all j0 rows (HV3-era, never scored), and the same two on j1 folds only (report).
      C1w = data/derived/hv2/c1w-s1.model, fixed (trained on j0 14400-17905 only, so out of sample on j1).
      Every r is scored with HV2's win logistic win ~ 1 + hand/10 + r (in-sample 3 parameters, as the C1w gate)
      and cross-fitted by fold (strict). Gains are game-cluster bootstraps of relative win cross-entropy.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

import importlib.util  # noqa: E402

# tests/c1w/fit.py under its own name ("fit" is HV2's recipe module, imported by tests/c1/fit2.py).
_spec = importlib.util.spec_from_file_location("c1wfit", Path(__file__).resolve().parents[1] / "c1w" / "fit.py")
c1wfit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c1wfit)  # form S, PARAMS, score(), hand_fit(), raw(); reused, not copied

fit2, hv2fit = c1wfit.fit2, c1wfit.hv2fit
F37, FALL, COLS = 37, 47, 55
HAND = fit2.HAND
C1W = "data/derived/hv2/c1w-s1.model"
C1W_SHA = "9687657e0762fbb802eaf119f16ffc0ab71a2f996f029b7dbd257236f8eee313"


def load(path):
    a = np.fromfile(path, dtype=np.float32).reshape(-1, COLS)
    assert len(a) % 2 == 0
    x = a[:, :FALL]
    result, game, team, source, mix = a[:, FALL + 1], a[:, FALL + 2].astype(np.int64), a[:, FALL + 5], \
        a[:, FALL + 6].astype(np.int64), a[:, FALL + 7].astype(np.int64)
    assert np.array_equal(game[0::2], game[1::2]) and np.all(team[0::2] != team[1::2])
    return dict(us=x[0::2], them=x[1::2], w=((result + 1) / 2)[0::2], game=game[0::2], source=source[0::2],
                mix=mix[0::2])


def c1w_r(d):
    """C1w's leaf r on the rows: 0.5*(D(us)-D(them)) - b*hand/10 with the registered b (tests/c1w/registered.h)."""
    assert hashlib.sha256(Path(C1W).read_bytes()).hexdigest() == C1W_SHA
    m = fit2.read_model(C1W)
    b = 0.43523445704311275  # reg::kB (tests/c1w/registered.h)
    return .5 * (m(d["us"][:, :F37]) - m(d["them"][:, :F37])) - b * d["us"][:, HAND].astype(np.float64) / 10


def oof(d, extra, cols, pf):
    r = np.zeros(len(d["w"]))
    for k in range(5):
        tr, te = pf != k, pf == k
        us, them, w = d["us"][tr][:, :cols], d["them"][tr][:, :cols], d["w"][tr]
        if extra is not None:
            us, them, w = np.r_[us, extra["us"][:, :cols]], np.r_[them, extra["them"][:, :cols]], np.r_[w, extra["w"]]
        _, b = c1wfit.hand_fit(us, w)
        m = c1wfit.train("S", us, them, w)
        r[te] = .5 * (c1wfit.raw(m, d["us"][te][:, :cols]) - c1wfit.raw(m, d["them"][te][:, :cols])) \
            - b * d["us"][te][:, HAND].astype(np.float64) / 10
        print(f"fold {k} cols {cols} extra {extra is not None}", flush=True)
    return r


def worker(j1, j0, cols):
    d = load(j1)
    return oof(d, load(j0) if j0 else None, cols, hv2fit.folds(d["game"]))


def subset_gain(base, new, game, mask):
    return fit2.bootstrap_gain(base[mask], new[mask], game[mask])


def gate(j1, j0, out):
    d, extra = load(j1), load(j0)
    pf = hv2fit.folds(d["game"])
    us, w, pg = d["us"], d["w"], d["game"]
    base = c1wfit.score(c1w_r(d), us, w, pf)
    rep = dict(rows=j1, rows_sha256=hashlib.sha256(Path(j1).read_bytes()).hexdigest(),
               extra=j0, extra_sha256=hashlib.sha256(Path(j0).read_bytes()).hexdigest(),
               games=int(len(np.unique(pg))), pairs=int(len(w)), extra_games=int(len(np.unique(extra["game"]))),
               draw_rate=round(float(np.mean(w == .5)), 4), params=c1wfit.PARAMS,
               c1w=dict(win_xent=round(base["ce"], 5), strict_win_xent=round(float(base["loss_strict"].mean()), 5),
                        lambda_cal=round(base["lam"], 3)))
    print("c1w", json.dumps(rep["c1w"]), flush=True)
    groups = {g: m for g, m in dict(library=d["source"] == 1, chooser=d["source"] == 2, pure=d["mix"] == 0, mixed=d["mix"] != 0).items() if m.any()}
    scored = {}
    specs = (("A37", F37, True), ("V2", FALL, True), ("A37_j1only", F37, False), ("V2_j1only", FALL, False))
    # Four independent OOF fits in parallel processes (LightGBM 8 threads each = 32), each loading the rows itself.
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(4) as pool:
        futures = {label: pool.submit(worker, j1, j0 if ex else None, cols) for label, cols, ex in specs}
        rs = {label: f.result() for label, f in futures.items()}
    for label, cols, ex in specs:
        s = c1wfit.score(rs[label], us, w, pf)
        scored[label] = s
        row = dict(win_xent=round(s["ce"], 5), lambda_cal=round(s["lam"], 3),
                   vs_c1w=fit2.bootstrap_gain(base["loss"], s["loss"], pg),
                   strict_vs_c1w=fit2.bootstrap_gain(base["loss_strict"], s["loss_strict"], pg),
                   by_group={g: subset_gain(base["loss"], s["loss"], pg, m) for g, m in groups.items()})
        rep[label] = row
        print(label, json.dumps(row), flush=True)
    rep["per_seat_part"] = fit2.bootstrap_gain(scored["A37"]["loss"], scored["V2"]["loss"], pg)
    pick = "V2" if scored["V2"]["ce"] <= scored["A37"]["ce"] else "A37"
    g = rep[pick]["vs_c1w"]
    rep["decision"] = dict(candidate=pick, gain_pct=g["gain_pct"], lo95_pct=g["lo95_pct"],
                           passed=bool(g["gain_pct"] >= 1.4 and g["lo95_pct"] > 0))
    print("decision", json.dumps(rep["decision"]), flush=True)
    Path(out).write_text(json.dumps(rep, indent=1) + "\n")


if __name__ == "__main__":  # (guard required: worker processes re-import this file)
    cmd, *args = sys.argv[1:]
    {"gate": gate}[cmd](*args)

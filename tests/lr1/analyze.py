"""LR1: error decomposition of the C1w direct-win leaf term on HV8 four-dark self-play rows (j1), zero new games.
Aggregates only; rows stay local. Run with build/venv-train python under cpu_lock (JUNQI_EV_ROW=LR1).

  analyze.py <j1.f32> <c1w.model> <cache_dir> <out.json>

Rows: tests/fw1/arena.cpp extract, 55 columns, consecutive (side-to-move team, other team) pairs.
C1w r = 0.5*(D(us)-D(them)) - kB*hand/10 (tests/fw1/gate.py c1w_r); win ~ 1 + hand/10 + r (in-sample 3 params
as tests/c1w/fit.py score(), plus a 5-fold cross-fitted variant by game with HV2's fold seed). Draws = 0.5.
Part 1: cross-entropy, excess over the draw floor, calibration, gain over hand-only, by phase/source/|hand|/alive,
        plus per-cell recalibration headroom (3 params refit inside the cell).
Part 2: per-game team-0 probability trajectories (8-row trailing mean): largest drop of the eventual loser,
        point of no return, draw settling ply, comebacks at ply 100.
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location("c1wfit", Path(__file__).resolve().parents[1] / "c1w" / "fit.py")
c1wfit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c1wfit)
fit2, hv2fit = c1wfit.fit2, c1wfit.hv2fit

COLS, F37, HAND = 55, 37, 35
C_PLY, C_ALIVE_US, C_ALIVE_THEM, C_MAT_US, C_MAT_THEM = 32, 14, 30, 10, 26
C_RES, C_GAME, C_PLY2, C_SEAT, C_TEAM, C_SRC, C_MIX = 48, 49, 50, 51, 52, 53, 54
KB = 0.43523445704311275  # reg::kB (tests/c1w/registered.h)
C1W_SHA = "9687657e0762fbb802eaf119f16ffc0ab71a2f996f029b7dbd257236f8eee313"
WIN = 8  # smoothing window in rows (~8 plies = two rounds of four seats)
PHASES = [(0, 40, "<40"), (40, 100, "40-99"), (100, 180, "100-179"), (180, 10 ** 9, "180+")]


def phase_of(ply):
    out = np.empty(len(ply), dtype=object)
    for lo, hi, name in PHASES:
        out[(ply >= lo) & (ply < hi)] = name
    return out


def load(path):
    a = np.fromfile(path, dtype=np.float32)
    assert a.size % COLS == 0, "column count mismatch"
    a = a.reshape(-1, COLS)
    assert len(a) % 2 == 0, "odd row count"
    us, them = a[0::2], a[1::2]
    checks = dict(rows=int(len(a)), pairs=int(len(us)),
                  same_game=bool(np.array_equal(us[:, C_GAME], them[:, C_GAME])),
                  same_ply=bool(np.array_equal(us[:, C_PLY2], them[:, C_PLY2])),
                  ply_col32_eq_col50=bool(np.array_equal(us[:, C_PLY], us[:, C_PLY2])),
                  teams_differ=bool(np.all(us[:, C_TEAM] != them[:, C_TEAM])),
                  team_values=sorted(np.unique(us[:, C_TEAM]).astype(int).tolist()),
                  seat_team_parity=float(np.mean(us[:, C_SEAT].astype(int) % 2 == us[:, C_TEAM].astype(int))),
                  same_viewer=bool(np.array_equal(us[:, C_SEAT], them[:, C_SEAT])),
                  results_opposite=bool(np.array_equal(us[:, C_RES], -them[:, C_RES])),
                  alive_mirror=bool(np.array_equal(us[:, C_ALIVE_US], them[:, C_ALIVE_THEM])
                                    and np.array_equal(us[:, C_ALIVE_THEM], them[:, C_ALIVE_US])),
                  material_mirror=bool(np.array_equal(us[:, C_MAT_US], them[:, C_MAT_THEM])),
                  hand_antisym_max=float(np.max(np.abs(us[:, HAND] + them[:, HAND]))),
                  hand_range=[float(us[:, HAND].min()), float(us[:, HAND].max())],
                  alive_values=sorted({(int(p), int(q)) for p, q in
                                       np.unique(us[:, [C_ALIVE_US, C_ALIVE_THEM]], axis=0)}),
                  source_values=sorted(np.unique(us[:, C_SRC]).astype(int).tolist()),
                  mix_values=sorted(np.unique(us[:, C_MIX]).astype(int).tolist()),
                  games=int(len(np.unique(us[:, C_GAME]))),
                  game_range=[int(us[:, C_GAME].min()), int(us[:, C_GAME].max())])
    return us, them, checks


def c1w_r(us, them, model, cache):
    if cache.exists():
        return np.load(cache)
    assert hashlib.sha256(Path(model).read_bytes()).hexdigest() == C1W_SHA
    m = fit2.read_model(model)
    r = .5 * (m(us[:, :F37]) - m(them[:, :F37])) - KB * us[:, HAND].astype(np.float64) / 10
    np.save(cache, r)
    return r


def fit_cols(cols, w, pf):
    beta, _ = hv2fit.logistic(cols, w)
    p = fit2.sigmoid(cols @ beta)
    strict = np.zeros(len(w))
    for k in range(5):
        bk, _ = hv2fit.logistic(cols[pf != k], w[pf != k])
        strict[pf == k] = fit2.sigmoid(cols[pf == k] @ bk)
    return beta, p, strict


def floor_of(w):
    return np.where(w == .5, np.log(2), 0.0)


def calib(p, w, bins=10):
    idx = np.minimum((p * bins).astype(int), bins - 1)
    out = []
    for b in range(bins):
        m = idx == b
        if m.any():
            out.append(dict(bin=f"{b / bins:.1f}-{(b + 1) / bins:.1f}", n=int(m.sum()),
                            pred=round(float(p[m].mean()), 4), obs=round(float(w[m].mean()), 4)))
    ece = sum(abs(c["pred"] - c["obs"]) * c["n"] for c in out) / len(p)
    return out, round(float(ece), 4)


def cell_stats(mask, S, game):
    w, flo = S["w"][mask], S["floor"][mask]
    lh, lc, lhs, lcs = (S[k][mask] for k in ("loss_hand", "loss_c1w", "loss_hand_s", "loss_c1w_s"))
    g = fit2.bootstrap_gain(lh, lc, game[mask], reps=500)
    gs = fit2.bootstrap_gain(lhs, lcs, game[mask], reps=500)
    # recalibration headroom: refit the 3-param logistic inside the cell (in-sample), relative to the global fit
    cols = S["cols"][mask]
    beta, ce_cell = hv2fit.logistic(cols, w)
    ce = float(lc.mean())
    _, ece = calib(S["p_c1w"][mask], w)
    return dict(pairs=int(mask.sum()), games=int(len(np.unique(game[mask]))),
                draw_share=round(float(np.mean(w == .5)), 3),
                ce_hand=round(float(lh.mean()), 5), ce_c1w=round(ce, 5),
                ce_c1w_strict=round(float(lcs.mean()), 5),
                excess_hand=round(float((lh - flo).mean()), 5), excess_c1w=round(float((lc - flo).mean()), 5),
                gain_vs_hand_pct=g["gain_pct"], gain_se=g["se_pct"],
                strict_gain_vs_hand_pct=gs["gain_pct"],
                excess_gain_pct=round(100 * float((lh - lc).mean() / (lh - flo).mean()), 2),
                bias=round(float(S["p_c1w"][mask].mean() - w.mean()), 4), ece=ece,
                recal_gain_pct=round(100 * (ce - ce_cell) / ce, 3),
                recal_beta=[round(float(v), 3) for v in beta])


def smooth(x):
    c = np.cumsum(np.r_[0.0, x])
    return (c[WIN:] - c[:-WIN]) / WIN  # trailing mean; element j covers rows j..j+WIN-1


def trajectories(us, p_c1w, w):
    game, ply, team = us[:, C_GAME].astype(np.int64), us[:, C_PLY2].astype(np.int64), us[:, C_TEAM].astype(int)
    p0 = np.where(team == 0, p_c1w, 1 - p_c1w)
    w0 = np.where(team == 0, w, 1 - w)
    order = np.lexsort((ply, game))
    game, ply, p0, w0 = game[order], ply[order], p0[order], w0[order]
    starts = np.r_[0, np.flatnonzero(np.diff(game)) + 1, len(game)]
    drops, noret, settle, comeback, lengths = [], [], [], {40: [], 100: [], 180: []}, []
    for s, e in zip(starts[:-1], starts[1:]):
        if e - s < 2 * WIN + 1:
            continue
        g_ply, g_p0, res0 = ply[s:e], p0[s:e], float(w0[s])
        sm = smooth(g_p0)
        sm_ply = g_ply[WIN - 1:]  # ply of the last row in each window
        length = int(g_ply[-1])
        lengths.append((res0, length))
        if res0 != .5:
            loser = sm if res0 == 0 else 1 - sm  # loser's smoothed probability
            d = loser[:-WIN] - loser[WIN:]  # disjoint consecutive windows
            j = int(np.argmax(d))
            drops.append(dict(ply=int(g_ply[j + WIN]), size=float(d[j]), length=length))
            above = np.flatnonzero(loser >= .5)
            noret.append(dict(ply=int(sm_ply[above[-1]]) if len(above) else -1, length=length,
                              never=bool(len(above) == 0), last_above=bool(len(above) and above[-1] == len(loser) - 1)))
            winner = 1 - loser
            for t in comeback:
                k = np.searchsorted(sm_ply, t, side="right") - 1
                if k >= 0 and length >= t:
                    comeback[t].append(float(winner[k]))
        else:
            out = np.flatnonzero((sm < .4) | (sm > .6))
            if len(out) == 0:
                settle.append(dict(ply=int(sm_ply[0]), length=length, settled=True, always=True))
            elif out[-1] == len(sm) - 1:
                settle.append(dict(ply=-1, length=length, settled=False, always=False))
            else:
                settle.append(dict(ply=int(sm_ply[out[-1] + 1]), length=length, settled=True, always=False))
    return drops, noret, settle, comeback, lengths


def hist_phase(plies):
    plies = np.asarray(plies)
    return {name: int(((plies >= lo) & (plies < hi)).sum()) for lo, hi, name in PHASES}


def q(x, qs=(.1, .25, .5, .75, .9)):
    return [round(float(v), 3) for v in np.quantile(x, qs)] if len(x) else []


def main(j1, model, cache_dir, out):
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    us, them, checks = load(j1)
    print("checks", json.dumps(checks), flush=True)
    w = ((us[:, C_RES].astype(np.float64) + 1) / 2)
    game = us[:, C_GAME].astype(np.int64)
    pf = hv2fit.folds(game)
    r = c1w_r(us, them, model, cache_dir / "c1w_r.npy")
    one, hand = np.ones(len(w)), us[:, HAND].astype(np.float64) / 10
    bh, p_hand, p_hand_s = fit_cols(np.c_[one, hand], w, pf)
    cols = np.c_[one, hand, r]
    bc, p_c1w, p_c1w_s = fit_cols(cols, w, pf)
    S = dict(w=w, floor=floor_of(w), cols=cols, p_c1w=p_c1w,
             loss_hand=fit2.row_loss(p_hand, w), loss_c1w=fit2.row_loss(p_c1w, w),
             loss_hand_s=fit2.row_loss(p_hand_s, w), loss_c1w_s=fit2.row_loss(p_c1w_s, w))
    per_game = {}
    for g, res, t in zip(game, us[:, C_RES], us[:, C_TEAM]):
        per_game.setdefault(int(g), float(res if t == 0 else -res))
    team0 = np.array(list(per_game.values()))
    rep = dict(rows=j1, rows_sha256=hashlib.sha256(Path(j1).read_bytes()).hexdigest(), checks=checks,
               team0_results=dict(win=int((team0 > 0).sum()), loss=int((team0 < 0).sum()),
                                  draw_or_trunc=int((team0 == 0).sum())),
               beta_hand=[float(v) for v in bh], beta_c1w=[float(v) for v in bc],
               r_sd=round(float(r.std()), 4))
    rep["overall"] = cell_stats(np.ones(len(w), bool), S, game)
    rep["calibration_c1w"], rep["ece_c1w"] = calib(p_c1w, w)
    rep["calibration_hand"], rep["ece_hand"] = calib(p_hand, w)
    splits = make_splits(us)
    rep["cells"] = {}
    for name, cells in splits.items():
        rep["cells"][name] = {}
        for c, m in cells.items():
            if m.sum() >= 500:
                rep["cells"][name][c] = cell_stats(m, S, game)
                print(name, c, json.dumps(rep["cells"][name][c]), flush=True)
            else:
                rep["cells"][name][c] = dict(pairs=int(m.sum()))
    # share of total loss / excess loss by phase
    tot, tot_ex = S["loss_c1w"].sum(), (S["loss_c1w"] - S["floor"]).sum()
    red = (S["loss_hand"] - S["loss_c1w"]).sum()
    rep["loss_share_by_phase"] = {n: dict(pairs_pct=round(100 * float(m.mean()), 1),
                                          loss_pct=round(100 * float(S["loss_c1w"][m].sum() / tot), 1),
                                          excess_pct=round(100 * float((S["loss_c1w"] - S["floor"])[m].sum() / tot_ex), 1),
                                          reduction_vs_hand_pct=round(100 * float((S["loss_hand"] - S["loss_c1w"])[m].sum() / red), 1))
                                  for n, m in splits["phase"].items()}
    part2(rep, us, p_c1w, w)
    Path(out).write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n")
    for k in ("overall", "loss_share_by_phase", "decisive", "comeback", "draws"):
        print(k, json.dumps(rep[k], ensure_ascii=False), flush=True)


def make_splits(us):
    ply = us[:, C_PLY2]
    ah = np.abs(us[:, HAND])
    au, at = us[:, C_ALIVE_US].astype(int), us[:, C_ALIVE_THEM].astype(int)
    splits = dict(
        phase={name: (ply >= lo) & (ply < hi) for lo, hi, name in PHASES},
        source=dict(library=us[:, C_SRC] == 1, chooser=us[:, C_SRC] == 2),
        hand={"0-25": ah < 25, "25-50": (ah >= 25) & (ah < 50), "50-100": (ah >= 50) & (ah < 100), "100+": ah >= 100},
        alive={"2v2": (au == 2) & (at == 2), "2v1 (mover 2)": (au == 2) & (at == 1),
               "1v2 (mover 1)": (au == 1) & (at == 2), "1v1": (au == 1) & (at == 1),
               "other": ~(((au == 1) | (au == 2)) & ((at == 1) | (at == 2)))},
        mix=dict(pure=us[:, C_MIX] == 0, mixed=us[:, C_MIX] != 0))
    # phase x alive and phase x source cross cells
    ph = phase_of(ply)
    splits["phase_x_source"] = {f"{a}|{b}": (ph == a) & m for a in [p[2] for p in PHASES]
                                for b, m in splits["source"].items()}
    splits["phase_x_alive"] = {f"{a}|{b}": (ph == a) & m for a in [p[2] for p in PHASES]
                               for b, m in splits["alive"].items() if b != "other"}
    return splits


def part2(rep, us, p_c1w, w):
    ply = us[:, C_PLY2]
    drops, noret, settle, comeback, lengths = trajectories(us, p_c1w, w)
    dp = [d["ply"] for d in drops]
    rel = [d["ply"] / max(d["length"], 1) for d in drops]
    rep["decisive"] = dict(
        games=len(drops), drop_ply_hist=hist_phase(dp),
        exposure_rows_by_phase=hist_phase(ply[w != .5]),  # decisive-game rows per phase (drop-rate denominator)
        drop_ply_quantiles=q(dp),
        drop_rel_quantiles=q(rel), drop_size_quantiles=q([d["size"] for d in drops]),
        length_quantiles=q([d["length"] for d in drops]),
        drop_hist_by_length={f"len {lo}-{hi - 1}": hist_phase([d["ply"] for d in drops if lo <= d["length"] < hi])
                             for lo, hi in ((0, 100), (100, 180), (180, 300), (300, 10 ** 9))},
        noreturn_hist=hist_phase([n["ply"] for n in noret if not n["never"]]),
        noreturn_never_above=int(sum(n["never"] for n in noret)),
        noreturn_quantiles=q([n["ply"] for n in noret if not n["never"]]),
        noreturn_rel_quantiles=q([n["ply"] / max(n["length"], 1) for n in noret if not n["never"]]),
        loser_above_at_end=int(sum(n["last_above"] for n in noret)))
    rep["comeback"] = {str(t): dict(games=len(v), winner_below_half=int(sum(x < .5 for x in v)),
                                    share=round(float(np.mean(np.array(v) < .5)), 3) if v else None,
                                    winner_below_0_3=int(sum(x < .3 for x in v)),
                                    winner_prob_quantiles=q(v)) for t, v in comeback.items()}
    sp = [s["ply"] for s in settle if s["settled"]]
    rep["draws"] = dict(games=len(settle), settled=len(sp), never_settled=int(sum(not s["settled"] for s in settle)),
                        always_in_band=int(sum(s["always"] for s in settle)),
                        settle_hist=hist_phase(sp), settle_quantiles=q(sp),
                        settle_rel_quantiles=q([s["ply"] / max(s["length"], 1) for s in settle if s["settled"]]),
                        length_quantiles=q([s["length"] for s in settle]))


if __name__ == "__main__":
    main(*sys.argv[1:])

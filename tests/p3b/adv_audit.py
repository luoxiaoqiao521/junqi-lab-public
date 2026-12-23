"""Advantage audit A (proposal docs/REPORTS/expert-proxy-proposal.md): how much does terminal_material bend HV16's
PPO updates? Zero training: one rollout batch of the production config, then offline decomposition.

usage (DJ venv, PYTHONPATH as tools/s16.py ENV):
  python tests/p3b/adv_audit.py collect <checkpoint> --envs 512 --out build/advaudit/hv16.npz   (GPU, ~3-5 min)
  python tests/p3b/adv_audit.py analyze build/advaudit/hv16.npz [--json build/advaudit/report.json]  (CPU, seconds)

collect: runs junqi.move_train with the s16 production arguments (terminal_material 1.0, quiet-draw opponent-pieces
0.5, length penalty 0.4, passes) warm-started from <checkpoint>, and replaces optimize() so the first rollout is
saved instead of trained on. Nothing is written to the checkpoint; the output dir only gets move_train's metadata.

analyze: A_full = ataraxos_returns(terminal_material=1), A_out = same with 0, A_mat = A_full - A_out
(the value target is pure W/D/L, so A_mat is the unbaselined material part c*(dM_t + .5 dM_t+1 + .25 dM_t+2 ...)).
Reports, overall / on trained rows (top 25% by |A_full|, as ataraxos_training_rows) / on big-piece rows (|dM_t| >= 7,
i.e. a division, army, marshal or bomb changed hands between this decision and the seat's next one):
  var share of A_mat, flip rate (A_out < 0 < A_full), MC excess (terminal return - V) on flipped rows,
  grab-then-lose rows (dM_t >= 5 and dM_t+1 + dM_t+2 <= -7), Jaccard of trained rows with / without material,
  quiet-draw and length-penalty trigger rates.
Gate (pre-registered): flip rate on trained big-piece rows < 3% -> candidate M skipped (material folded into other
runs only); >= 10% and MC excess on flipped rows < 0 -> run candidate M; in between -> M at lower priority.
"""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

PROD = ["--envs", "1536", "--minibatch", "512", "--epochs", "1", "--damping", "0.005", "--damping-end", "0.005",
        "--target-kl", "0.1", "--entropy", "0.004", "--greedy-fraction", "0", "--quiet-draw-penalty", "0.5",
        "--quiet-draw-penalty-basis", "opponent-pieces", "--max-plies", "800", "--length-penalty-start", "500",
        "--length-penalty", "0.4", "--terminal-material", "1.0", "--headquarters-material", "0.0",
        "--opening-plies", "20", "--opening-weight", "4.0", "--allow-pass", "--precision", "bf16",
        "--lr", "1e-9", "--lr-end", "1e-9"]  # copy of tools/s16.py COMMON (+ a harmless lr; optimize never runs)
KEEP = ("targets", "material", "outcome_probs", "quiet_draw_prediction", "quiet_draw_fraction", "terminal_returns",
        "trajectories")


class _Saved(Exception):
    pass


def collect(args):
    from junqi import move_train

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    def dump(model, learner, optimizer, rollout, config, *rest, **kw):
        arrays = {k: np.asarray(getattr(rollout, k)) for k in KEEP if getattr(rollout, k, None) is not None}
        arrays["frame_lengths"] = np.asarray(rollout.frame_lengths, dtype=np.int64)
        arrays["plies"] = np.asarray(rollout.obs["global"][:, 2])
        arrays["config"] = np.array(json.dumps({"quiet_draw_penalty": config.quiet_draw_penalty,
                                                "terminal_material": config.terminal_material,
                                                "advantage_quantile": config.advantage_quantile,
                                                "envs": config.envs, "checkpoint": args.checkpoint}))
        np.savez_compressed(out, **arrays)
        raise _Saved

    move_train.optimize = dump  # run_workers looks optimize up at call time
    prod = list(PROD)
    prod[prod.index("--envs") + 1] = str(args.envs)
    argv = ["--ruleset", "four-dark-v1", "--output-dir", str(out.parent / "run"), "--device", "cuda", "--threads",
            "8", "--updates", "1", "--seed", str(args.seed), "--warm-start", args.checkpoint] + prod
    try:
        move_train.main(argv)
    except _Saved:
        print(json.dumps({"stage": "collect", "out": str(out), "envs": args.envs}))
        return
    sys.exit("move_train ended without reaching optimize()")


def successors(traj, frames):
    nxt = np.full(int(traj.max()) + 1, -1, dtype=np.intp)
    succ = np.full(len(traj), -1, dtype=np.intp)
    end = len(traj)
    for length in reversed(frames):
        start = end - length
        t = traj[start:end]
        succ[start:end] = nxt[t]
        nxt[t] = np.arange(start, end)
        end = start
    return succ


def trained(a, quantile):
    mag = np.abs(a)
    return mag >= max(0.01, float(np.quantile(mag, quantile)))


def stats(mask, a_full, a_out, a_mat, excess):
    n = int(mask.sum())
    if n == 0:
        return {"n": 0}
    flip = mask & (a_out < 0) & (a_full > 0)
    var_full = float(np.var(a_full[mask]))
    return {"n": n,
            "var_share_mat": float(np.var(a_mat[mask]) / var_full) if var_full > 0 else None,
            "mean_abs_mat_over_out": float(np.abs(a_mat[mask]).mean() / max(np.abs(a_out[mask]).mean(), 1e-12)),
            "flip_rate": float(flip.sum() / n),
            "mc_excess_flipped": float(excess[flip].mean()) if flip.any() else None,
            "mc_excess_all": float(excess[mask].mean())}


def analyze(args):
    from junqi.move_train import ataraxos_returns

    z = np.load(args.npz)
    cfg = json.loads(str(z["config"]))
    r = SimpleNamespace(**{k: z[k] for k in KEEP if k in z.files})
    r.frame_lengths = [int(x) for x in z["frame_lengths"]]
    qdp = cfg["quiet_draw_penalty"]
    a_full = ataraxos_returns(r, qdp, 1.0)[0].astype(np.float64)
    a_out = ataraxos_returns(r, qdp, 0.0)[0].astype(np.float64)
    a_mat = a_full - a_out
    succ = successors(r.trajectories, r.frame_lengths)
    has = succ >= 0
    dm = np.zeros(len(succ))
    dm[has] = r.material[succ[has]] - r.material[has]            # worth units (team worth 228)
    s1 = np.where(has, succ, 0)
    dm1 = np.where(has, dm[s1], 0.0)
    s2 = np.where(has & (succ[s1] >= 0), succ[s1], 0)
    dm2 = np.where(has & (succ[s1] >= 0), dm[s2], 0.0)
    v = r.outcome_probs[:, 2] - r.outcome_probs[:, 0] - qdp * r.quiet_draw_prediction
    ret = r.terminal_returns if hasattr(r, "terminal_returns") else r.targets
    excess = ret - v
    q = cfg["advantage_quantile"]
    tr_full, tr_out = trained(a_full, q), trained(a_out, q)
    big = np.abs(dm) >= 7
    grab_lose = (dm >= 5) & (dm1 + dm2 <= -7)
    allm = np.ones(len(a_full), bool)
    draws = r.targets == 0
    rep = {"config": cfg, "rows": int(len(a_full)),
           "all": stats(allm, a_full, a_out, a_mat, excess),
           "trained": stats(tr_full, a_full, a_out, a_mat, excess),
           "big_piece": stats(big, a_full, a_out, a_mat, excess),
           "trained_big_piece": stats(tr_full & big, a_full, a_out, a_mat, excess),
           "grab_then_lose": stats(grab_lose, a_full, a_out, a_mat, excess),
           "grab_then_lose_mean_a_mat": float(a_mat[grab_lose].mean()) if grab_lose.any() else None,
           "grab_then_lose_mean_a_out": float(a_out[grab_lose].mean()) if grab_lose.any() else None,
           "jaccard_trained_with_vs_without_material": float((tr_full & tr_out).sum() / max((tr_full | tr_out).sum(), 1)),
           "big_piece_share_trained_with": float(big[tr_full].mean()), "big_piece_share_trained_without": float(big[tr_out].mean()),
           "draw_row_share": float(draws.mean()),
           "quiet_penalty_row_share": float((r.quiet_draw_fraction > 0).mean()) if hasattr(r, "quiet_draw_fraction") else None,
           "length_penalised_row_share": float((np.abs(ret - r.targets) > 1e-6).mean())}
    fl = rep["trained_big_piece"].get("flip_rate")
    mc = rep["trained_big_piece"].get("mc_excess_flipped")
    rep["gate"] = ("skip M" if fl is not None and fl < 0.03 else
                   "run M" if fl is not None and fl >= 0.10 and mc is not None and mc < 0 else "M at lower priority")
    text = json.dumps(rep, indent=1)
    print(text)
    if args.json:
        Path(args.json).write_text(text, encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("checkpoint")
    c.add_argument("--envs", type=int, default=512)
    c.add_argument("--seed", type=int, default=91000)
    c.add_argument("--out", default="build/advaudit/hv16.npz")
    a = sub.add_parser("analyze")
    a.add_argument("npz")
    a.add_argument("--json")
    args = p.parse_args()
    collect(args) if args.cmd == "collect" else analyze(args)


if __name__ == "__main__":
    main()

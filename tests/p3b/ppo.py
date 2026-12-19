"""P3B-0C short PPO from the imitation cold start. Self-play: the learner plays all four seats of G parallel games in the
DeepJunqi referee (random layouts), sampling at temperature 1; positions from every seat are training data.
Reward from the mover's side: win +1, loss -1, draw -draw_penalty, games reaching max_plies are draws (penalised).
Advantage = reward - value (value = P(win) - P(loss) from the outcome head, at rollout time), normalised per update.
Loss = clipped PPO policy loss + value_weight * outcome cross-entropy - entropy_coef * entropy. AdamW without lerp.

  ppo.py <init model.pt> <out_dir> --minutes 45 [--games 64] [--max-plies 600] [--draw-penalty 0.3] [--lr 1e-5]
Resumable: start from out_dir/model.pt if present. One JSON line per iteration.
"""
import argparse
import json
import os
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, "D:/junqi-lab/tests/p3b")
import bench0b as B  # noqa: E402
from imitate_train import batch, KEYS  # noqa: E402
from junqi import judge  # noqa: E402
from junqi.agent import four_dark_policy_inputs  # noqa: E402


def load(path, dev):
    ck = torch.load(path, map_location="cpu")
    net = B.AtaraxosMoveNet(**ck["config"])
    net.load_state_dict(ck["state"], strict=False)
    net.phase_scale = net.phase_scale.float()
    B.use_cpu_features(net)
    return net.to(dev), ck


def rollout(net, dev, games, max_plies, seed, rng, frozen=None, opp_frac=0.0):
    frozen = [] if frozen is None else (frozen if isinstance(frozen, list) else [frozen])
    """Play `games` games; in a fraction `opp_frac` one team (random) is the frozen net and only learner moves are kept.
    Returns rows (game, team, view, acts, k, logp, value), winners, plies."""
    gs = [judge.game_from_layouts(judge.random_layouts(seed + i), first=int(rng.integers(4)), direction=1) for i in range(games)]
    frozen_team = [int(rng.integers(2)) if frozen and rng.random() < opp_frac else -1 for _ in range(games)]
    frozen_pick = [int(rng.integers(len(frozen))) if frozen else -1 for _ in range(games)]
    plies = [0] * games
    rows = []  # (game, team, view, acts, k, logp, value)
    net.eval()
    prof = dict(obs=0.0, feat=0.0, fwd=0.0, frozen=0.0, step=0.0)  # seconds per rollout phase (O1 profile)
    with torch.no_grad():
        while True:
            live = [i for i in range(games) if not gs[i].done and plies[i] < max_plies]
            if not live:
                break
            t0 = time.time()
            views, acts_l, jids_l = [], [], []
            for i in live:
                v, a, j = four_dark_policy_inputs(gs[i], net.history_length)
                views.append({k: np.asarray(v[k]) for k in KEYS}); acts_l.append(np.asarray(a, np.int16)); jids_l.append(j)
            d = {k: np.stack([v[k] for v in views]) for k in KEYS}
            d["legal"] = np.concatenate(acts_l)
            d["offsets"] = np.concatenate([[0], np.cumsum([len(a) for a in acts_l])]).astype(np.int64)
            d["label"] = np.zeros(len(live), np.int16); d["outcome"] = np.zeros(len(live), np.int8)
            t1 = time.time()
            obs, legal, _, _ = batch(d, np.arange(len(live)), dev)
            t2 = time.time()
            logits, out = net(obs, legal, return_outcome_logits=True)
            p = torch.softmax(logits.float(), -1).cpu().numpy()
            po = torch.softmax(out.float(), -1).cpu().numpy()
            t3 = time.time()
            fz = [n for n, i in enumerate(live) if int(gs[i].turn) % 2 == frozen_team[i]]
            for f in sorted({frozen_pick[live[n]] for n in fz}):
                sel = [n for n in fz if frozen_pick[live[n]] == f]
                fh = frozen[f].history_length
                df = d
                if fh != net.history_length:  # history is right-aligned (latest last): keep the newest fh events
                    df = dict(d)
                    df["history"] = d["history"][:, -fh:] if fh < d["history"].shape[1] else np.concatenate(
                        [np.full((len(live), fh - d["history"].shape[1], d["history"].shape[2]), -1, d["history"].dtype), d["history"]], 1)
                # only the rows this frozen net moves for (O1 profile: a full-batch forward here cost half the rollout)
                fo, fleg, _, _ = batch(df, np.asarray(sel), dev)
                fl, _ = frozen[f](fo, fleg, return_outcome_logits=True)
                fp = torch.softmax(fl.float(), -1).cpu().numpy()
                p[sel] = 0.0
                p[np.asarray(sel)[:, None], np.arange(fp.shape[1])[None, :]] = fp
            t4 = time.time()
            fzs = set(fz)
            for n, i in enumerate(live):
                pr = p[n, :len(acts_l[n])].astype(np.float64)
                pr /= pr.sum()
                k = int(rng.choice(len(pr), p=pr))
                if n not in fzs:
                    rows.append((i, int(gs[i].turn) % 2, views[n], acts_l[n], k, float(np.log(max(pr[k], 1e-12))),
                                 float(po[n, 2] - po[n, 0]), int(gs[i].turn)))
                gs[i].step(int(jids_l[n][k]), canonical=True)
                plies[i] += 1
            t5 = time.time()
            for key, dt in zip(prof, (t1 - t0, t2 - t1, t3 - t2, t4 - t3, t5 - t4)):
                prof[key] += dt
    winners = [int(g.winner) if g.done else -1 for g in gs]
    rollout.profile = {k: round(v, 1) for k, v in prof.items()}
    return rows, winners, plies


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("init")
    ap.add_argument("out")
    ap.add_argument("--minutes", type=float, default=45)
    ap.add_argument("--games", type=int, default=64)
    ap.add_argument("--max-plies", type=int, default=600)
    ap.add_argument("--draw-penalty", type=float, default=0.3)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--clip", type=float, default=0.2)
    ap.add_argument("--value-weight", type=float, default=0.5)
    ap.add_argument("--entropy", type=float, default=0.01)
    ap.add_argument("--opp-frac", type=float, default=0.5, help="share of games with one team = frozen init net")
    ap.add_argument("--target-kl", type=float, default=0.02, help="stop the update when approx KL exceeds this")
    ap.add_argument("--pool", nargs="*", default=[], help="extra frozen opponent checkpoints (init is always in the pool)")
    ap.add_argument("--snapshot-every", type=int, default=0, help="add a frozen snapshot of the learner to the pool every N iterations (max 4)")
    ap.add_argument("--ema", type=float, default=0.0, help="EMA decay per iteration for model-ema.pt (0 = off)")
    ap.add_argument("--gae", type=float, default=0.0, help="GAE lambda per seat trajectory with gamma 1 (0 = Monte-Carlo return - value)")
    ap.add_argument("--accum", type=int, default=1, help="minibatches per optimizer step (effective minibatch = batch * accum; DeepJunqi: 128 x 4 GPUs)")
    ap.add_argument("--kl-coef", type=float, default=0.0, help="penalty on KL(sampling policy || current), k3 estimator (DeepJunqi uses 0.1)")
    ap.add_argument("--keep-every", type=int, default=0, help="keep a numbered snapshot snap/it######(-ema).pt every N iterations (0 = off)")
    a = ap.parse_args()
    torch.set_num_threads(6)
    torch.backends.mha.set_fastpath_enabled(False)
    import torch_directml
    dev = torch_directml.device()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    resume = out / "model.pt"
    net, ck = load(resume if resume.exists() else a.init, dev)
    state = ck.get("ppo", dict(iteration=0, games=0, positions=0, seed=7_000_000))
    opt = B.AdamW(net.parameters(), a.lr)
    if (out / "opt.pt").exists() and resume.exists():  # full resume: Adam moments and step count travel with model.pt
        o = torch.load(out / "opt.pt", map_location="cpu")
        if o.get("iteration") == state["iteration"]:
            opt.t = o["t"]
            for dst, src in zip(opt.m + opt.v, o["m"] + o["v"]):
                dst.copy_(src.to(dst.device))
    frozen = []
    if a.opp_frac > 0:
        for pth in [a.init] + a.pool:
            f, _ = load(pth, dev)
            frozen.append(f.eval())
    snapshots = []
    ema = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()} if a.ema > 0 else None
    rng = np.random.default_rng(state["seed"] + state["iteration"])
    t_end = time.time() + 60 * a.minutes if a.minutes > 0 else float("inf")
    while time.time() < t_end and not (out / "stop").exists():
        t0 = time.time()
        rows, winners, plies = rollout(net, dev, a.games, a.max_plies, state["seed"] + state["games"], rng, frozen, a.opp_frac)
        t1 = time.time()
        # targets from the mover's side
        z, cls = [], []
        for (gi, team, *_rest) in rows:
            w = winners[gi]
            if w < 0:
                z.append(-a.draw_penalty); cls.append(1)
            else:
                z.append(1.0 if w == team else -1.0); cls.append(2 if w == team else 0)
        z = np.asarray(z, np.float32)
        val = np.asarray([r[6] for r in rows], np.float32)
        if a.gae > 0:  # per (game, seat) trajectory: delta_t = V_{t+1} - V_t, last delta = z - V_T; A_t = sum lambda^k delta
            adv = np.zeros(len(rows), np.float32)
            traj = {}
            for idx_r, r in enumerate(rows):
                traj.setdefault((r[0], r[7]), []).append(idx_r)
            for ids in traj.values():
                acc = 0.0
                for pos in range(len(ids) - 1, -1, -1):
                    j = ids[pos]
                    nxt = z[j] if pos == len(ids) - 1 else val[ids[pos + 1]]
                    acc = (nxt - val[j]) + a.gae * acc
                    adv[j] = acc
        else:
            adv = z - val
        adv = (adv - adv.mean()) / (adv.std() + 1e-6)
        d = {k: np.stack([r[2][k] for r in rows]) for k in KEYS}
        d["legal"] = np.concatenate([r[3] for r in rows])
        d["offsets"] = np.concatenate([[0], np.cumsum([len(r[3]) for r in rows])]).astype(np.int64)
        d["label"] = np.asarray([r[4] for r in rows], np.int16)
        d["outcome"] = np.asarray(cls, np.int8)
        oldlp = torch.tensor([r[5] for r in rows])
        advt = torch.from_numpy(adv)
        net.train()
        n = len(rows)
        stats = []
        ratio0 = None
        stop = False
        micro = 0
        opt.zero_grad()
        for _ in range(a.epochs):
            if stop:
                break
            order = rng.permutation(n)
            for i in range(0, n - a.batch + 1, a.batch):
                idx = order[i:i + a.batch]
                obs, legal, label, outcome = batch(d, idx, dev)
                logits, outl = net(obs, legal, return_outcome_logits=True)
                lp_all = torch.log_softmax(logits, -1).masked_fill(legal < 0, 0.0)
                oh = torch.nn.functional.one_hot(label, legal.shape[1]).to(dev)
                lp = (lp_all * oh).sum(-1)
                ent = -(torch.softmax(logits, -1).masked_fill(legal < 0, 0.0) * lp_all).sum(-1).mean()
                ratio = torch.exp(lp - oldlp[idx].to(dev))
                kl = float((oldlp[idx].to(dev) - lp).mean())
                if ratio0 is None:
                    ratio0 = float((ratio - 1).abs().mean())  # before any update: rollout/training consistency
                if kl > a.target_kl:
                    stop = True
                    break
                A = advt[idx].to(dev)
                pol = -torch.minimum(ratio * A, ratio.clamp(1 - a.clip, 1 + a.clip) * A).mean()
                lo = torch.log_softmax(outl, -1)
                vl = -(lo * torch.nn.functional.one_hot(outcome, 3).to(dev)).sum(-1).mean()
                loss = pol + a.value_weight * vl - a.entropy * ent
                if a.kl_coef > 0:
                    log_r = lp - oldlp[idx].to(dev)
                    loss = loss + a.kl_coef * (torch.exp(log_r) - 1 - log_r).mean()
                (loss / a.accum).backward()
                micro += 1
                if micro % a.accum == 0:
                    opt.step(a.lr)
                    opt.zero_grad()
                stats.append((float(pol), float(vl), float(ent), float((ratio - 1).abs().mean())))
        state["iteration"] += 1
        if ema is not None:
            with torch.no_grad():
                for k_, v_ in net.state_dict().items():
                    if v_.dtype.is_floating_point:
                        ema[k_].mul_(a.ema).add_(v_.detach().cpu(), alpha=1 - a.ema)
                    else:
                        ema[k_] = v_.detach().cpu().clone()
            torch.save(dict(config=ck["config"], state=ema, ppo=state, provenance=ck.get("provenance")), out / "model-ema.pt")
        if a.snapshot_every and state["iteration"] % a.snapshot_every == 0 and frozen:
            snap, _ = load(out / "model.pt", dev) if (out / "model.pt").exists() else (None, None)
            if snap is not None:
                snapshots.append(snap.eval())
                if len(snapshots) > 4:
                    snapshots.pop(0)
                frozen[:] = frozen[:1 + len(a.pool)] + snapshots
        state["games"] += a.games
        state["positions"] += n
        s = np.asarray(stats) if stats else np.zeros((1, 4))
        draws = sum(w < 0 for w in winners)
        row = dict(iteration=state["iteration"], games=state["games"], positions=n, mean_plies=round(float(np.mean(plies)), 1),
                   draws=round(draws / a.games, 3), capped=sum(p >= a.max_plies for p in plies),
                   team0_wins=round(sum(w == 0 for w in winners) / a.games, 3), policy_loss=round(float(s[:, 0].mean()), 4),
                   value_ce=round(float(s[:, 1].mean()), 4), entropy=round(float(s[:, 2].mean()), 3),
                   ratio_dev=round(float(s[:, 3].mean()), 4), ratio0=round(ratio0 or -1, 4), updates=len(stats), rollout_s=round(t1 - t0), update_s=round(time.time() - t1),
                   rollout_profile=getattr(rollout, "profile", None))
        print(json.dumps(row), flush=True)
        def save(obj, path):  # atomic: an interrupted write never leaves a truncated checkpoint
            torch.save(obj, str(path) + ".tmp")
            os.replace(str(path) + ".tmp", path)
        weights = dict(config=ck["config"], state={k: v.detach().cpu() for k, v in net.state_dict().items()}, ppo=dict(state),
                       provenance=ck.get("provenance"))
        save(dict(iteration=state["iteration"], t=opt.t, m=[x.cpu() for x in opt.m], v=[x.cpu() for x in opt.v]), out / "opt.pt")
        save(weights, out / "model.pt")
        if a.keep_every and state["iteration"] % a.keep_every == 0:
            (out / "snap").mkdir(exist_ok=True)
            save(weights, out / "snap" / f"it{state['iteration']:06d}.pt")
            if ema is not None:
                save(dict(weights, state=ema), out / "snap" / f"it{state['iteration']:06d}-ema.pt")
    print(json.dumps(dict(stage="segment done", **state)), flush=True)


if __name__ == "__main__":
    main()

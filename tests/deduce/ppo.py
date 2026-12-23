"""Continuous training of the deducing player from real game results (PPO as in DeepJunqi's move_train: lambda returns 0.5 / 0.8, top quarter of advantages, KL to the player that made the moves).
Team learner+learner against a pool; a third of the games are learner against learner, so it also meets enemies that deduce. gen11916 is never used here.
usage: ppo.py cuda|cpu RUNDIR START_SPEC UPDATES [GAMES] [LR]     resumable: continues from RUNDIR/last.pt"""
import json, os, sys, time
import numpy as np, torch, torch.nn.functional as Fn
from core2 import LIB, NC, Env, Lib, player, soft, worth, TRAIN
from junqi.move_train import source_uniform_log_prior
POOL, ODDS = ("SELF", "gen18118", "hv16", "djh1", "n1223", "n1223+lib"), (.34, .14, .14, .14, .1, .14)
W, SIZE, CLIP, KL, ENT, MAGNET, KIND = .5, 768, .2, .1, .004, .005, .03

def play(me, foes, r, B):
    """whole games; learner moves are drawn from its own probabilities, frozen opponents play their top move"""
    L = TRAIN[np.stack([r.choice(len(TRAIN), 4, replace=False) for _ in range(B)])]; e = Env(L, r.integers(4, size=B)); team, foe, gid = r.integers(2, size=B), r.choice(len(POOL), B, p=ODDS), np.arange(B); who = np.zeros((B, 4), int); i = np.arange(B); who[i, 1 - team] = foe; who[i, (3 - team) % 4] = foe
    nets = [me, *foes]; res = np.zeros(B); S = []; looks = 0
    while True:
        over, win = e.state(); res[gid[over]] = win[over]
        if over.all(): break
        if over.mean() > .12: k = np.flatnonzero(~over); e, who, gid = e.fork(k), who[k], gid[k]
        on = e.see(); looks += len(on); own = who[on, e.seat[on]]; act = np.zeros(len(e.first), np.int64)
        for k, p in enumerate(nets):
            z = on[own == k]
            for lo in range(0, len(z), 1024):
                q = z[lo:lo + 1024]; G = e.guess[q, e.seat[q]].copy() if k == 0 else None; pad, lg, v = p.look(e, q); pr = soft(lg, pad); n = np.arange(len(q))
                if k: act[q] = pad[n, pr.argmax(1)]; continue
                c = (np.log(np.maximum(pr, 1e-30)) + np.where(pad >= 0, r.gumbel(size=pr.shape), -np.inf)).argmax(1); act[q] = pad[n, c]; D, at = e.others(q)
                S.append(({a[0]: b for a, b in ()} | {"o_" + x: y[q] for x, y in e.obs.items()} | dict(D=D.astype(np.uint16), at=at.astype(np.int8), y=e.truth(q, at), G=G, act=c, val=v, g=gid[q], s=e.seat[q].astype(np.int8), f=foe[gid[q]]), pad.astype(np.int32), pr.astype(np.float32)))
        e.play(on, act[on])
    wide = max(p.shape[1] for _, p, _ in S); D = {k: np.concatenate([x[k] for x, *_ in S]) for k in S[0][0]}; D["pad"] = np.concatenate([np.pad(p, ((0, 0), (0, wide - p.shape[1])), constant_values=-1) for _, p, _ in S]); D["p"] = np.concatenate([np.pad(p, ((0, 0), (0, wide - p.shape[1]))) for *_, p in S])
    vs = {POOL[k]: round(float(np.mean(np.where(res[foe == k] < 0, .5, res[foe == k] == team[foe == k]))), 3) for k in range(1, len(POOL)) if (foe == k).any()}; return D, res, vs, looks

def returns(D, res):
    """per seat and game, backwards: advantage with lambda 0.5, outcome target (loss, draw, win) with lambda 0.8"""
    n = len(D["g"]); o = np.lexsort((np.arange(n), D["g"].astype(np.int64) * 4 + D["s"])); key = (D["g"].astype(np.int64) * 4 + D["s"])[o]; last = np.r_[key[1:] != key[:-1], True]; v = D["val"][o].astype(np.float64); p = np.exp(v - v.max(1, keepdims=True)); p /= p.sum(1, keepdims=True); w = res[D["g"][o]]; end = np.zeros((n, 3)); end[np.arange(n), np.where(w < 0, 1, np.where(w == D["s"][o] % 2, 2, 0))] = 1
    x = p[:, 2] - p[:, 0]; A, T = np.zeros(n), np.zeros((n, 3)); a, t = 0., None
    for i in range(n - 1, -1, -1):
        if last[i]: a = end[i, 2] - end[i, 0] - x[i]; t = end[i]
        else: a = x[i + 1] - x[i] + .5 * a; t = .2 * p[i + 1] + .8 * t
        A[i], T[i] = a, t
    adv, tar = np.empty(n, np.float32), np.empty((n, 3), np.float32); adv[o], tar[o] = A, T; return adv, tar

def learn(m, opt, D, adv, tar, r, lr):
    cut = max(.01, np.quantile(np.abs(adv), .75)); top = np.flatnonzero(np.abs(adv) >= cut); more = r.choice(len(adv), len(top) // 3, replace=False); rows = r.permutation(np.r_[top, more]); use = np.r_[np.ones(len(top), bool), np.zeros(len(more), bool)]; is_top = np.zeros(len(adv), bool); is_top[top] = True; st = []
    for lo in range(0, max(1, len(rows) - SIZE + 1), SIZE):
        q = rows[lo:lo + SIZE]; pad = D["pad"][q]; pad = pad[:, :int((pad >= 0).sum(1).max())]; o = {k[2:]: D[k][q] for k in D if k.startswith("o_")}; x, legal, dd, at = m.tensors(o, pad, D["D"][q], D["at"][q].astype(np.int64)); G = torch.as_tensor(D["G"][q], device=m.dev)
        with torch.autocast(device_type="cuda", dtype=torch.bfloat16, enabled=m.dev == "cuda"): lg, v, k, sup = m(x, legal, dd, at, guess=G)
        lp = torch.log_softmax(lg.float().masked_fill(legal < 0, -1e9), 1); p = lp.exp(); ok = legal >= 0; old = torch.as_tensor(D["p"][q][:, :pad.shape[1]], device=m.dev).clamp_min(1e-8).log(); a = torch.as_tensor(D["act"][q], device=m.dev)[:, None]; A = torch.as_tensor(adv[q], device=m.dev); w = torch.as_tensor(is_top[q], device=m.dev).float()
        ratio = (lp.gather(1, a) - old.gather(1, a))[:, 0].exp(); pg = -(torch.minimum(ratio * A, ratio.clamp(1 - CLIP, 1 + CLIP) * A) * w).sum() / w.sum().clamp_min(1); kl = (p * (lp - old) * ok).sum(1).mean(); ent = -(p * lp * ok).sum(1).mean(); prior = source_uniform_log_prior(legal, torch.float32, pass_remaining=x["pass_remaining"]); mag = (p * (lp - prior) * ok).masked_fill(~ok, 0).sum(1).mean()
        vl = -(torch.as_tensor(tar[q], device=m.dev) * torch.log_softmax(v.float(), 1)).sum(1).mean(); y = torch.as_tensor(D["y"][q].astype(np.int64), device=m.dev); kk = torch.log_softmax(k.float().masked_fill((sup[..., None] & m.bit) == 0, -1e4), 2); kd = -kk.gather(2, y.clamp_min(0)[..., None])[..., 0][y >= 0].mean()
        loss = pg + vl + KL * kl - ENT * ent + MAGNET * mag + KIND * kd
        if not torch.isfinite(loss): raise FloatingPointError("loss")
        opt.zero_grad(set_to_none=True); loss.backward(); gn = torch.nn.utils.clip_grad_norm_(m.parameters(), .267); opt.step(); st.append(torch.stack((pg, vl, kl, ent, kd, gn)).detach())
    return torch.stack(st).mean(0).cpu().tolist(), len(rows)

if __name__ == "__main__":
    dev, run, spec, updates = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]); B = int(sys.argv[5]) if len(sys.argv) > 5 else 2048; lr = float(sys.argv[6]) if len(sys.argv) > 6 else 4e-6; os.makedirs(run, exist_ok=True)
    if dev == "cuda": import ctypes; ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    last, state = f"{run}/last.pt", f"{run}/state.pt"; go = os.path.exists(last) and os.path.exists(state); m = Lib(last if go else spec, dev); m.w = W; m.requires_grad_(True); opt = torch.optim.Adam([dict(params=list(m.net.parameters()), lr=lr), dict(params=[*m.inp.parameters(), *m.kind.parameters()], lr=10 * lr)]); u0, ema = 0, None
    if go: x = torch.load(state, map_location=dev, weights_only=False); opt.load_state_dict(x["opt"]); u0, ema = x["u"], x["ema"]
    ema = ema or {k: v.detach().clone() for k, v in m.state_dict().items()}; foes = [player(f, dev) for f in POOL[1:]]
    for u in range(u0 + 1, updates + 1):
        if os.path.exists(f"{run}/stop"): break
        t0 = time.time(); r = np.random.default_rng([77, u]); D, res, vs, looks = play(m, foes, r, B); t1 = time.time(); adv, tar = returns(D, res); st, n = learn(m, opt, D, adv, tar, r, lr)
        for k, v in m.state_dict().items(): ema[k].lerp_(v.detach(), .2) if v.is_floating_point() else None
        m.save(last + ".tmp", W); os.replace(last + ".tmp", last); torch.save(dict(opt=opt.state_dict(), u=u, ema=ema), state + ".tmp"); os.replace(state + ".tmp", state)
        if u % 5 == 0: now = {k: v.detach().clone() for k, v in m.state_dict().items()}; m.load_state_dict(ema); m.save(f"{run}/ema{u:04d}.pt", W); m.load_state_dict(now)
        line = dict(u=u, games=u * B, samples=len(adv), trained=n, **dict(zip(("pg", "value", "kl", "entropy", "kind", "grad"), [round(x, 4) for x in st])), bits=round(st[4] / np.log(2), 3), draws=round(float((res < 0).mean()), 3), versus=vs, looks=looks, play=round(t1 - t0), learn=round(time.time() - t1)); open(f"{run}/log.jsonl", "a").write(json.dumps(line) + "\n"); print(json.dumps(line), flush=True); del D

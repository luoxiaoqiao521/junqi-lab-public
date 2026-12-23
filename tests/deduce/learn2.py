"""Learning for the one-look library player (core.Lib). Two kinds of examples from the same games:
branches: at uncertain decisions the true game is copied once per candidate move and played on DEPTH moves (every seat with its own view); the loss is linear in the comparison, so it learns the
          average gain for what the seat can see and never copies an all-knowing move. guesses: true kinds of the hidden pieces, known once a game is over.
usage: learn.py gather cuda|cpu OUT.npz SPEC DECISIONS SEED [GAMES] | learn.py train cuda|cpu SPEC OUT.pt LR EPOCHS BETA KINDWEIGHT W DATA.npz ..."""
import sys, time
import numpy as np, torch, torch.nn.functional as Fn
from core import NC, TRAIN, Env, Lib, ask, player, soft, worth
DEPTH, K, FLOOR, SURE, SHARE, EXTRA = 20, 4, .02, .97, .25, .2; GIVES = 30.; FOES, ODDS = ("gen18118", "hv16", "djh1"), (.25, .3, .25, .2)      # gen11916 is never used here: it is the independent examiner
def compare(nets, who, e, rows, forced, team):
    x = e.fork(rows); x.seat = e.seat[rows]; x.play(np.arange(len(rows)), forced); w, looks, tail = who[rows], 0, []
    for t in range(DEPTH):
        if x.state()[0].all(): break
        on = x.see(); pad, pr, raw = ask(nets, w, x, on); looks += len(on); z = np.full(len(rows), np.nan)
        if t >= DEPTH - 4: z[on] = np.where(x.seat[on] % 2 == team[on], 1, -1) * worth(raw[on]); tail.append(z)
        x.play(on, pad[on, pr[on].argmax(1)])
    over, win = x.state(); end = np.where(win < 0, 0., np.where(win == team, 1., -1.))
    with np.errstate(all="ignore"): leaf = np.nanmean(np.stack(tail), 0) if tail else end
    return np.where(over, end, leaf), looks
def keep(e, rows, pad, pr, raw):
    D, at = e.others(rows); w = 0 if pad is None else pad.shape[1]; d = {"o_" + k: v[rows].copy() for k, v in e.obs.items()}; d.update(D=D.copy(), at=at.astype(np.int8), y=e.truth(rows, at), G=e.guess[rows, e.seat[rows]].copy(), pad=pad[rows].astype(np.int32), p=pr[rows].astype(np.float32), val=raw[rows]); return d
def gather(dev, out, spec, want, seed, B=768):
    """B >= 1024: one wave of games gives all decisions, so every stage of the game is covered evenly; EXTRA: share of the other own moves kept to learn guessing only"""
    share = SHARE if B < 1024 else min(1., SHARE * want / (GIVES * B)); extra = EXTRA * share / SHARE; want = want if B < 1024 else 10 ** 9
    me = player(spec, dev); nets = [me] + [player(f, dev) for f in FOES]; r = np.random.default_rng(seed); t0 = time.time(); S, looks, got, waves = [], 0, 0, 0
    while got < want and not (waves and want == 10 ** 9):
        L = TRAIN[np.stack([r.choice(len(TRAIN), 4, replace=False) for _ in range(B)])]; e = Env(L, r.integers(4, size=B)); team = r.integers(2, size=B); foe = r.choice(4, B, p=ODDS); who = np.zeros((B, 4), int); i = np.arange(B); who[i, 1 - team] = foe; who[i, (3 - team) % 4] = foe; ply = 0; waves += 1
        while got < want:
            over, _ = e.state()
            if (~over).sum() < .12 * B: break
            if over.mean() > .2: k = np.flatnonzero(~over); e, team, who = e.fork(k), team[k], who[k]
            on = e.see(); pad, pr, raw = ask(nets, who, e, on); looks += len(on); own = on[e.seat[on] % 2 == team[on]]; mine = own[pr[own].max(1) < SURE]; pick = mine[r.random(len(mine)) < share]; ex = own[r.random(len(own)) < extra]
            if len(ex): S.append(dict(keep(e, ex, pad, pr, raw), act=np.full((len(ex), K), -1, np.int64), q=np.full((len(ex), K), np.nan, np.float32), ply=np.full(len(ex), ply), foe=who[ex, (e.seat[ex] + 1) % 4]))
            if len(pick):
                o = np.argsort(-pr[pick], 1)[:, :K]; ok = np.take_along_axis(pr[pick], o, 1) >= FLOOR; k = ok.sum(1) > 1; pick, o, ok = pick[k], o[k], ok[k]
            if len(pick):
                rows = np.repeat(pick, ok.sum(1)); q = np.full(o.shape, np.nan, np.float32); q[ok], l = compare(nets, who, e, rows, pad[rows, o[ok]], team[rows]); looks += l; got += len(pick)
                S.append(dict(keep(e, pick, pad, pr, raw), act=np.where(ok, np.take_along_axis(pad[pick], o, 1), -1), q=q, ply=np.full(len(pick), ply), foe=who[pick, (e.seat[pick] + 1) % 4]))
            m = pad[on, pr[on].argmax(1)]; g = np.log(np.maximum(pr[on], 1e-30)) + r.gumbel(size=pr[on].shape); g[pad[on] < 0] = -np.inf; m = np.where(r.random(len(on)) < (.5 if ply < 16 else .08), pad[on, g.argmax(1)], m); e.play(on, m); ply += 1
        print("decisions", got, "of", want, "looks", looks, round(time.time() - t0), "s", flush=True)
    W = max(x["pad"].shape[1] for x in S); D = {k: np.concatenate([np.pad(x[k], ((0, 0), (0, W - x[k].shape[1])), constant_values=-1 if k == "pad" else 0) if k in ("pad", "p") else x[k] for x in S]) for k in S[0]}; np.savez(out, **D); a = D["q"] - D["q"][:, :1]; a = a[D["act"][:, 0] >= 0]
    print("saved", len(a), "decisions and", len(D["q"]) - len(a), "guess-only positions", "| typical difference between two moves", round(float(np.nanstd(a[:, 1:])), 3), "| second choice against first", round(float(np.nanmean(a[:, 1])), 4), "+-", round(float(np.nanstd(a[:, 1]) / len(a) ** .5), 4), flush=True)
def run(m, D, rows, guess):
    o = {k[2:]: D[k][rows] for k in D if k.startswith("o_")}; pad = D["pad"][rows]; pad = pad[:, :max(1, int((pad >= 0).sum(1).max()))]; G = torch.as_tensor(D["G"][rows], device=m.dev) if guess else None
    with torch.autocast(device_type="cuda", dtype=torch.bfloat16, enabled=m.dev == "cuda"): lg, v, k, sup = m(*m.tensors(o, pad, D["D"][rows], D["at"][rows].astype(np.int64)), guess=G)
    ok = (sup[..., None] & m.bit) != 0; return torch.log_softmax(lg.float().masked_fill(torch.as_tensor(pad < 0, device=m.dev), -1e9), 1), v.float(), torch.log_softmax(k.float().masked_fill(~ok, -1e4), 2), pad
def target(D, rows, pad, dev):
    q, act, p = np.nan_to_num(D["q"][rows]), D["act"][rows], D["p"][rows][:, :pad.shape[1]]; ok = act >= 0; col = (pad[:, None, :] == act[:, :, None]).argmax(2); pc = np.take_along_axis(p, col, 1) * ok; base = (pc * q).sum(1, keepdims=True) / np.maximum(pc.sum(1, keepdims=True), 1e-9); A = np.zeros_like(p); np.add.at(A, (np.repeat(np.arange(len(rows)), ok.sum(1)), col[ok]), ((q - base) * ok)[ok]); return torch.as_tensor(A, device=dev), torch.as_tensor(p, device=dev)
def kinds(k, D, rows, dev):
    y = torch.as_tensor(D["y"][rows].astype(np.int64), device=dev); return -k.gather(2, y.clamp_min(0)[..., None])[..., 0][y >= 0]
def test(m, D, rows, guess):
    a, b, c, h = [], [], [], []
    with torch.no_grad():
        for lo in range(0, len(rows), 512):
            q = rows[lo:lo + 512]; lp, _, k, pad = run(m, D, q, guess); A, old = target(D, q, pad, m.dev); i = torch.arange(len(q), device=m.dev); t0, t1 = old.argmax(1), lp.argmax(1); a.append((A[i, t1] - A[i, t0]).cpu()); b.append(((lp.exp() - old) * A).sum(1).cpu()); c.append((t0 != t1).float().cpu()); h.append(kinds(k, D, q, m.dev).cpu())
    a, b, c, h = [torch.cat(x).numpy() for x in (a, b, c, h)]; z = D["act"][rows][:, 0] >= 0; a, b, c = a[z], b[z], c[z]; s = len(a) ** .5
    return f"gain per 1000 decisions: top move {1000 * a.mean():+.1f} +- {1000 * a.std() / s:.1f}, mixture {1000 * b.mean():+.1f} +- {1000 * b.std() / s:.1f} | changed {100 * c.mean():.1f}% | hidden piece {h.mean() / np.log(2):.3f} bits"
def train(dev, spec, out, lr, epochs, beta, kw, w, files):
    Z = [dict(np.load(f)) for f in files]; W = max(z["pad"].shape[1] for z in Z); r = np.random.default_rng(1); t0 = time.time(); guess = w > 0
    for z in Z:
        for k, fill in (("pad", -1), ("p", 0)): z[k] = np.pad(z[k], ((0, 0), (0, W - z[k].shape[1])), constant_values=fill)
    cut = [len(z["pad"]) - max(8, len(z["pad"]) // 10) for z in Z]; at = np.cumsum([0] + [len(z["pad"]) for z in Z]); D = {k: np.concatenate([z[k] for z in Z]) for k in Z[0]}; use = np.concatenate([np.arange(a, a + c) for a, c in zip(at, cut)]); hold = np.concatenate([np.arange(a + c, b) for a, b, c in zip(at, at[1:], cut)])
    m = Lib(spec.removesuffix("+lib"), dev); m.w = w; m.requires_grad_(True); new = [*m.inp.parameters(), *m.kind.parameters()]; opt = torch.optim.AdamW([dict(params=list(m.net.parameters()), lr=lr), dict(params=new, lr=30 * lr)], weight_decay=0.); base = [g["lr"] for g in opt.param_groups]; size = 512 if dev == "cuda" else 16; total = max(1, int(epochs * len(use) / size)); step = 0
    print("start:", test(m, D, hold, guess), "| learn", len(use), "check", len(hold), flush=True)
    while step < total:
        order = r.permutation(use)
        for lo in range(0, len(order) - size + 1, size):
            q = order[lo:lo + size]; lp, v, k, pad = run(m, D, q, guess); A, old = target(D, q, pad, dev); p = lp.exp(); ok = torch.as_tensor(pad >= 0, device=dev); kl = (p * (lp - old.clamp_min(1e-8).log()) * ok).sum(1).mean(); vo = torch.log_softmax(torch.as_tensor(D["val"][q], device=dev), 1); vk = (vo.exp() * (vo - torch.log_softmax(v, 1))).sum(1).mean()
            loss = -(p * A).sum(1).sum() / (A != 0).any(1).sum().clamp_min(1) + beta * kl + .1 * vk + kw * kinds(k, D, q, dev).mean()
            for g, b in zip(opt.param_groups, base): g["lr"] = b * min(1, (step + 1) / 10) * (1 - .8 * step / total)
            opt.zero_grad(set_to_none=True); loss.backward(); torch.nn.utils.clip_grad_norm_(m.parameters(), .267); opt.step(); step += 1
            if step % max(1, total // 4) == 0: print("step", step, "of", total, "kl", round(float(kl), 4), "|", test(m, D, hold, guess), round(time.time() - t0), "s", flush=True)
            if step >= total: break
    m.save(out, w); print("saved", out, flush=True)
if __name__ == "__main__":
    a = sys.argv
    if a[1] == "gather": gather(a[2], a[3], a[4], int(a[5]), int(a[6]), *map(int, a[7:8]))
    else: train(a[2], a[3], a[4], *map(float, a[5:10]), a[10:])

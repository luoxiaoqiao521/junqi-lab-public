"""How well are hidden pieces known: library facts, the network's own guess, and both together. usage: guess.py cuda SPEC DATA.npz [N]"""
import sys, numpy as np, torch
from core import Lib
from learn2 import run
dev, spec, f = sys.argv[1:4]; N = int(sys.argv[4]) if len(sys.argv) > 4 else 6000; Z = np.load(f); n = len(Z["ply"]); rows = np.arange(n - n // 10, n)[:N] if n > 100 else np.arange(n); D = {k: Z[k][rows] for k in Z.files}; m = Lib(spec.removesuffix("+lib"), dev); W = (0, .3, .6, 1.); CUT = (.01, .03, .08); out = {}
with torch.no_grad():
    for lo in range(0, len(rows), 512):
        q = np.arange(lo, min(lo + 512, len(rows))); _, _, k, _ = run(m, D, q, False); at = torch.as_tensor(D["at"][q].astype(np.int64), device=dev); live = at >= 0; y = torch.as_tensor(D["y"][q].astype(np.int64), device=dev); G = torch.zeros(len(q), 75, 12, device=dev); r, c = torch.nonzero(live, as_tuple=True); G[r, at[r, c]] = k[r, c].clamp_min(-7.).float(); ply = torch.as_tensor(D["ply"][q], device=dev)[:, None].expand_as(at)[live]
        def add(name, p): t = p[torch.arange(len(p), device=dev), y[live]]; out.setdefault(name, []).append(torch.stack((ply.float(), -(t.clamp_min(1e-4)).log2(), (p.argmax(1) == y[live]).float(), *[(t < c).float() for c in CUT], *[(p >= c).sum(1).float() for c in CUT]), 1).cpu())
        add("network guess", k[live].exp())
        for w in W: m.w = w; M, *_ = m.match(torch.as_tensor(D["D"][q].astype(np.int32), device=dev), G); P = M.reshape(len(q), 75, 12).gather(1, at.clamp_min(0)[..., None].expand(-1, -1, 12))[live]; add(f"library, guess weight {w}", P); add(f"  half/half with network, {w}", .5 * P + .5 * k[live].exp())
for name, x in out.items():
    x = torch.cat(x).numpy(); print(f"{name:34s} bits {x[:, 1].mean():.3f} right {x[:, 2].mean():.3f} | by move <60 {x[x[:, 0] < 60, 1].mean():.2f} 60-130 {x[(x[:, 0] >= 60) & (x[:, 0] < 130), 1].mean():.2f} 130-200 {x[(x[:, 0] >= 130) & (x[:, 0] < 200), 1].mean():.2f} 200+ {x[x[:, 0] >= 200, 1].mean():.2f} | truth cut at 1/3/8% " + "/".join(f"{100 * v:.1f}" for v in x[:, 3:6].mean(0)) + " kinds left " + "/".join(f"{v:.1f}" for v in x[:, 6:9].mean(0)))

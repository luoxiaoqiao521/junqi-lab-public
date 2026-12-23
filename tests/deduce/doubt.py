"""Is this enemy's formation in the library? Replays finished games (no network); bank = the 9,895 main formations, so about a fifth of the seats are strangers. Fits a small rule on half of the games."""
import pickle, sys, time, json
import numpy as np, torch
from core import *
torch.set_num_threads(12); t0 = time.time(); H = [h for f in ("gen18118", "hv16") for h in pickle.load(open(f"rounds-{f}.pkl", "rb"))[:1600:2]]; N = len(H); e = Env(np.stack([h["layouts"].reshape(4, 25) for h in H]), [h["first"] for h in H]); A = [h["actions"] for h in H]
key = {tuple(x) for x in TRAIN.tolist()}; inn = np.array([[tuple(h["layouts"].reshape(4, 25)[q].tolist()) in key for q in range(4)] for h in H]); X, Y, P, G = [], [], [], []; r = np.random.default_rng(0)
for t in range(400):
    if time.time() - t0 > 60: break
    on = e.see(); a = np.array([A[k][t] for k in on]); q = e.seat[on]
    s = np.flatnonzero(r.random(len(on)) < .05); k = on[s]; o = (q[s][:, None] + np.arange(1, 4)) % 4
    if len(k): X.append(e.fact[k, q[s]].reshape(-1, 4, 25)[np.arange(len(k))[:, None], o]); Y.append(inn[k[:, None], o]); P.append(np.repeat(t, len(k))); G.append(k)
    c = a.copy(); m = a < NC; c[m] = PERM[q[m], a[m] // CELLS] * CELLS + PERM[q[m], a[m] % CELLS]; e.play(on, c)
X, Y, P, G = [np.concatenate(x) for x in (X, Y, P, G)]; print("views", len(X), "to move", t, "strangers", round(1 - Y.mean(), 3), round(time.time() - t0), "s", flush=True)
bank = torch.nn.functional.one_hot(torch.as_tensor(TRAIN, dtype=torch.long), 12).reshape(len(TRAIN), 300).float(); f = (bank.mean(0).reshape(25, 12) * .97 + .03 / 12); bit = 1 << torch.arange(12); F_ = []
for lo in range(0, len(X), 1000):
    ok = ((torch.as_tensor(X[lo:lo + 1000].astype(np.int64))[..., None] & bit) != 0).float(); n = len(ok); left = (((1 - ok.reshape(-1, 300)) @ bank.T) < .5).sum(1).float(); F_.append(torch.stack((left, (ok.reshape(-1, 25, 12) * f).sum(2).clamp_min(1e-6).log().sum(1)), 1))
Z = torch.cat(F_).numpy(); y = Y.reshape(-1).astype(float); p = np.repeat(P, 3); g = np.repeat(G, 3); c, lp = np.log(np.maximum(Z[:, 0], .5) / len(TRAIN)), Z[:, 1]; B = np.stack((np.ones(len(y)), c, lp, np.log1p(p)), 1); use = (Z[:, 0] > 0); tr = use & (g % 2 == 0); te = use & (g % 2 == 1); w = np.zeros(4)
for _ in range(60): z = 1 / (1 + np.exp(-B[tr] @ w)); w += np.linalg.solve((B[tr] * (z * (1 - z))[:, None]).T @ B[tr] + 1e-3 * np.eye(4), B[tr].T @ (y[tr] - z))
z = 1 / (1 + np.exp(-B[te] @ w)); print("rule", np.round(w, 3).tolist(), "| no formation fits:", round(float((~use).mean()), 3), "of these strangers", round(float(1 - y[~use].mean()), 3))
for a, b in ((0, .2), (.2, .5), (.5, .8), (.8, .9), (.9, .95), (.95, .98), (.98, .995), (.995, 1.01)): m = (z >= a) & (z < b); print(f"says {a:.3f}-{b:.3f}: share {m.mean():.3f}, truly in library {y[te][m].mean() if m.any() else 0:.3f}")
for lo, hi in ((0, 40), (40, 80), (80, 120), (120, 160), (160, 400)): m = te & (p >= lo) & (p < hi); q = 1 / (1 + np.exp(-B[m] @ w)); print(f"move {lo}-{hi}: library seats recognised (>=.98) {np.mean(q[y[m] == 1] >= .98):.2f}, strangers wrongly recognised {np.mean(q[y[m] == 0] >= .98):.3f}, formations left library {np.median(Z[m][y[m] == 1, 0]):.0f} strangers {np.median(Z[m][y[m] == 0, 0]):.0f}")
json.dump(dict(w=w.tolist(), base=float(y.mean())), open("doubt.json", "w"))

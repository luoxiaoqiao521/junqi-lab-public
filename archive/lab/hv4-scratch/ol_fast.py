"""OL1: train the fast leaf value (flat sparse MLP ensemble) on search-leaf rows (ol_leaf.cpp) against game outcomes,
compare with the per-phase hand logistic on dev leaf rows, and export the model for leafnet.h.
Usage: ol_fast.py <train.pos,...> <dev.pos,...> <out.bin>
Config (env, required): OF_SEEDS, OF_EPOCHS (fixed, no early stopping), OF_H1, OF_H2. stdout: one JSON line."""
import json
import os
import struct
import sys
import numpy as np
import torch
import torch.nn as nn

IN = 129 * 24 + 17
COLS = 8 + IN


def need(name):
    if name not in os.environ:
        raise SystemExit(f"missing config {name}")
    return int(os.environ[name])


def load(paths):
    return np.concatenate([np.fromfile(p, "<f4").reshape(-1, COLS) for p in paths.split(",")])


def phase(ply):
    return np.select([ply < 60, ply < 160], [0, 1], 2)


def bce(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def hand_fit(P):
    a, b = np.zeros(3), np.zeros(3)
    for ph in range(3):
        m = phase(P[:, 2]) == ph
        x = torch.from_numpy(P[m, 5].astype(np.float64)) / 100
        y = torch.from_numpy(P[m, 6].astype(np.float64))
        w = torch.zeros(2, dtype=torch.float64, requires_grad=True)
        opt = torch.optim.LBFGS([w], max_iter=200)

        def closure():
            opt.zero_grad()
            loss = nn.functional.binary_cross_entropy_with_logits(w[0] * x + w[1], y)
            loss.backward()
            return loss
        opt.step(closure)
        a[ph], b[ph] = w.detach().numpy()
    return a, b


def hand_prob(D, a, b):
    ph = phase(D[:, 2])
    return 1 / (1 + np.exp(-(a[ph] * D[:, 5] / 100 + b[ph])))


def main():
    torch.set_num_threads(16)
    seeds, epochs, h1, h2 = need("OF_SEEDS"), need("OF_EPOCHS"), need("OF_H1"), need("OF_H2")
    P, D = load(sys.argv[1]), load(sys.argv[2])
    a, b = hand_fit(P)
    X, Y = torch.from_numpy(P[:, 8:]), torch.from_numpy(P[:, 6])
    XD = torch.from_numpy(D[:, 8:])
    nets, probs = [], []
    for s in range(seeds):
        torch.manual_seed(s + 1)
        rng = np.random.default_rng(s + 1)
        net = nn.Sequential(nn.Linear(IN, h1), nn.ReLU(), nn.Linear(h1, h2), nn.ReLU(), nn.Linear(h2, 1))
        opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-4)
        for _ in range(epochs):
            for i in np.array_split(rng.permutation(len(P)), max(1, len(P) // 512)):
                loss = nn.functional.binary_cross_entropy_with_logits(net(X[i]).squeeze(1), Y[i])
                opt.zero_grad()
                loss.backward()
                opt.step()
        net.eval()
        with torch.no_grad():
            probs.append(torch.cat([torch.sigmoid(net(XD[i:i + 8192]).squeeze(1)) for i in range(0, len(D), 8192)]).numpy())
        nets.append(net)
    y = D[:, 6]
    lh, le = bce(hand_prob(D, a, b), y), bce(np.mean(probs, 0), y)
    ids, inv = np.unique(D[:, 0], return_inverse=True)
    n, d = np.bincount(inv), np.bincount(inv, le - lh)
    rng = np.random.default_rng(7)
    boot = rng.integers(len(n), size=(2000, len(n)))
    ci = np.percentile(d[boot].sum(1) / n[boot].sum(1), [2.5, 97.5])
    root = D[:, 7] == 1
    out = dict(train_rows=len(P), dev_rows=len(D), dev_games=len(n), hand=round(float(lh.mean()), 4),
               ensemble=round(float(le.mean()), 4), rel=round(float(le.mean() / lh.mean() - 1), 4),
               ci=[round(float(x), 4) for x in ci],
               seeds_rel=[round(float(bce(p, y).mean() / lh.mean() - 1), 4) for p in probs],
               root_rel=round(float(le[root].mean() / lh[root].mean() - 1), 4),
               leaf_rel=round(float(le[~root].mean() / lh[~root].mean() - 1), 4),
               hand_a=[round(float(x), 4) for x in a], hand_b=[round(float(x), 4) for x in b])
    with open(sys.argv[3], "wb") as f:
        f.write(struct.pack("<4i", seeds, IN, h1, h2))
        for name in ("w1", "b1", "w2", "b2", "w3", "b3"):
            for net in nets:
                l1, l2, l3 = net[0], net[2], net[4]
                arr = dict(w1=l1.weight.T, b1=l1.bias, w2=l2.weight.T, b2=l2.bias, w3=l3.weight[0], b3=l3.bias)[name]
                f.write(arr.detach().contiguous().numpy().astype("<f4").tobytes())
        f.write(np.asarray(a, "<f8").tobytes() + np.asarray(b, "<f8").tobytes())
    print(json.dumps(out))


if __name__ == "__main__":
    main()

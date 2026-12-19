"""Expert-iteration net v2 (generation 0): same-depth win-probability policy targets, expected-score value
blended with the judge's value ~12 plies ahead, separate policy trunk, static square table and exact combat odds.
Usage: net_train2.py <dark> <epochs> <out_prefix>
Config (env, required): TAU_P (policy temperature in win-probability units), MIX (weight of the judge's move),
LAMBDA_W (weight of the judge value k plies ahead in the value target), K_PLIES."""
import json
import os
import struct
import sys
import numpy as np
import torch

W = "D:/junqi-lab/data/derived/hv4/"
NODES, F, G, S = 129, 24, 17, 8
POS = 8 + NODES * F + G
# refit per phase on the v2 data (expected score incl. draws; the old map was overconfident mid-game)
SLOPE = {0: (.0409, .0436, .0121), 1: (.0337, .0438, .0086)}


def need(name):
    if name not in os.environ:
        raise SystemExit(f"missing config {name}")
    return float(os.environ[name])


def winp(score, ply, dark):
    a = np.select([ply < 60, ply < 160], [SLOPE[dark][0], SLOPE[dark][1]], SLOPE[dark][2])
    return 1 / (1 + np.exp(-a * np.clip(score, -400, 400)))


def load(tag, dark):
    name = os.environ.get(f"{tag.upper()}_TAG", f"v2-{tag}")
    P = np.fromfile(f"{W}{name}-{dark}.pos", dtype="<f4").reshape(-1, POS)
    C = np.fromfile(f"{W}{name}-{dark}.cand", dtype="<f4").reshape(-1, 16)
    idx = {int(i): k for k, i in enumerate(P[:, 0])}
    pos_of = np.array([idx[int(i)] for i in C[:, 0]], dtype=np.int64)
    return P, C, pos_of


def targets(P, C, pos_of, dark, tau, mix, lam, k_plies):
    """Vectorised. Value: expected score (draws 0.5) blended with the judge's win probability about k plies later
    for the same game, sign-flipped for the other team. Policy: softmax over same-depth (final-depth) moves in
    win-probability space, mixed with the judge's move; shallower moves get no soft mass."""
    value = P[:, 7].astype(np.float64)
    judge_p = winp(P[:, 6], P[:, 2], dark)
    game, ply, team = P[:, 1].astype(np.int64), P[:, 2].astype(np.int64), P[:, 3].astype(np.int64) % 2
    key = game * 1_000_000 + ply
    order = np.argsort(key, kind="stable")
    skey = key[order]
    j = np.searchsorted(skey, key + k_plies, side="left")
    ahead = judge_p.copy()
    ok = j < len(order)
    jj = order[np.minimum(j, len(order) - 1)]
    ok &= game[jj] == game
    ahead[ok] = np.where(team[jj[ok]] == team[ok], judge_p[jj[ok]], 1 - judge_p[jj[ok]])
    vt = (1 - lam) * value + lam * ahead
    n = len(P)
    depth = C[:, 4]
    maxd = np.full(n, -1.0)
    np.maximum.at(maxd, pos_of, depth)
    final = depth == maxd[pos_of]
    wp = winp(C[:, 3], P[pos_of, 2], dark)
    wmax = np.full(n, -1.0)
    np.maximum.at(wmax, pos_of[final], wp[final])
    e = np.where(final, np.exp((wp - wmax[pos_of]) / tau), 0.0)
    z = np.zeros(n)
    np.add.at(z, pos_of, e)
    soft = (1 - mix) * e / np.maximum(z[pos_of], 1e-12) + mix * C[:, 5]
    return vt.astype(np.float32), soft.astype(np.float32)


class Net(torch.nn.Module):
    def __init__(self, squares, h=128):
        super().__init__()
        self.sq = torch.from_numpy(squares)
        self.acc = torch.nn.Linear(NODES * F, h)
        self.v1 = torch.nn.Linear(h + G, 32)
        self.v2 = torch.nn.Linear(32, 1)
        self.pc = torch.nn.Linear(h + G, 32)
        self.p1 = torch.nn.Linear(32 + 2 * F + 2 * S + 6, 64)
        self.p2 = torch.nn.Linear(64, 1)

    def forward(self, nodes, glob, cp, cf, ct, cx):
        h = torch.relu(self.acc(nodes))
        hg = torch.cat([h, glob], 1)
        value = self.v2(torch.relu(self.v1(hg))).squeeze(1)
        ctx = torch.relu(self.pc(hg))
        nf = nodes.reshape(len(nodes), NODES, F)
        x = torch.cat([ctx[cp], nf[cp, cf], nf[cp, ct], self.sq[cf], self.sq[ct], cx], 1)
        return value, self.p2(torch.relu(self.p1(x))).squeeze(1)


def batch(P, C, pos_of, vt, st, sel):
    remap = -np.ones(len(P), dtype=np.int64)
    remap[sel] = np.arange(len(sel))
    m = remap[pos_of] >= 0
    c = C[m]
    cx = np.concatenate([c[:, 6:7], c[:, 8:13]], 1).astype(np.float32)
    return (torch.from_numpy(P[sel, 8:8 + NODES * F]), torch.from_numpy(P[sel, 8 + NODES * F:]),
            torch.from_numpy(remap[pos_of[m]]), torch.from_numpy(c[:, 1].astype(np.int64)), torch.from_numpy(c[:, 2].astype(np.int64)),
            torch.from_numpy(cx), torch.from_numpy(vt[sel]), torch.from_numpy(st[m]), torch.from_numpy(c[:, 5]))


def losses(net, b):
    nodes, glob, cp, cf, ct, cx, vt, st, best = b
    value, logit = net(nodes, glob, cp, cf, ct, cx)
    n = len(nodes)
    vloss = torch.nn.functional.binary_cross_entropy_with_logits(value, vt)
    mx = torch.full((n,), -1e9).scatter_reduce(0, cp, logit, "amax")
    z = torch.zeros(n).scatter_add(0, cp, torch.exp(logit - mx[cp]))
    logp = logit - mx[cp] - torch.log(z[cp])
    ploss = -torch.zeros(n).scatter_add(0, cp, st * logp).mean()
    bl = torch.full((n,), -1e9).scatter_reduce(0, cp, torch.where(best > 0, logit, torch.full_like(logit, -1e9)), "amax")
    above = torch.zeros(n).scatter_add(0, cp, (logit > bl[cp]).float())
    return vloss, ploss, (above < 1).float().mean(), (above < 2).float().mean()


def export(net, path):
    with open(path, "wb") as f:
        f.write(struct.pack("<iiiiii", 0x4E455432, NODES, F, G, S, net.acc.out_features))
        for t in (net.acc.weight.T, net.acc.bias, net.v1.weight.T, net.v1.bias, net.v2.weight.T, net.v2.bias,
                  net.pc.weight.T, net.pc.bias, net.p1.weight.T, net.p1.bias, net.p2.weight.T, net.p2.bias, net.sq):
            f.write(t.detach().contiguous().numpy().astype("<f4").tobytes())


def main():
    dark, epochs, prefix = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    tau, mix, lam, kp = need("TAU_P"), need("MIX"), need("LAMBDA_W"), need("K_PLIES")
    torch.manual_seed(5); torch.set_num_threads(16)
    rng = np.random.default_rng(5)
    squares = np.fromfile(f"{W}squares.f32", dtype="<f4").reshape(NODES, S)
    tr, dv = load("train", dark), load("dev", dark)
    frac = float(os.environ.get("FRAC", "1"))
    if frac < 1:  # learning curve: keep the first fraction of training games
        P, C, pos_of = tr
        games = np.unique(P[:, 1])
        keep = np.isin(P[:, 1], games[:max(1, int(len(games) * frac))])
        remap = -np.ones(len(P), dtype=np.int64)
        remap[keep] = np.arange(keep.sum())
        cm = keep[pos_of]
        tr = (P[keep], C[cm], remap[pos_of[cm]])
    t_tr, t_dv = targets(*tr, dark, tau, mix, lam, kp), targets(*dv, dark, tau, mix, lam, kp)
    net = Net(squares)
    opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-5)
    dsel = np.arange(len(dv[0]))
    for ep in range(epochs):
        net.train()
        order = rng.permutation(len(tr[0]))
        for b in range(0, len(order), 256):
            vl, pl, _, _ = losses(net, batch(*tr, *t_tr, order[b:b + 256]))
            opt.zero_grad(); (pl + vl).backward(); opt.step()
        net.eval()
        with torch.no_grad():
            vl, pl, t1, t2 = losses(net, batch(*dv, *t_dv, dsel))
        print(json.dumps(dict(epoch=ep, dev_value_bce=round(float(vl), 4), dev_policy_ce=round(float(pl), 4),
                              dev_top1_judge=round(float(t1), 4), dev_top2_judge=round(float(t2), 4))), flush=True)
    torch.save(net.state_dict(), prefix + ".pt")
    export(net, prefix + ".bin")


if __name__ == "__main__":
    main()

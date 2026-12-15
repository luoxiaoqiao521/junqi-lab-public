"""Expert-iteration net, generation 0: imitate the judge search (policy over root moves, value).
Usage: net_train.py <dark> <out_prefix> [epochs]
Config (env, all required to be explicit in runs): TAU (soft-target temperature, eval units), MIX (weight of
the judge's best move vs the soft distribution), FINAL_W (weight of the final result in the value target)."""
import json
import os
import struct
import sys
import numpy as np
import torch

W = "D:/junqi-lab/data/derived/hv2/"
NODES, F, G = 129, 24, 8
POS = 8 + NODES * F + G
# per-phase logistic slopes of P(win) on eval (fitted on team-eval rows; ply <60, <160, >=160)
SLOPE = {0: (.050, .072, .140), 1: (.044, .087, .200)}


def need(name):
    if name not in os.environ:
        raise SystemExit(f"missing config {name}")
    return float(os.environ[name])


def load(tag, dark):
    P = np.fromfile(f"{W}net-{tag}-{dark}.pos", dtype="<f4").reshape(-1, POS)
    C = np.fromfile(f"{W}net-{tag}-{dark}.cand", dtype="<f4").reshape(-1, 12)
    order = np.argsort(C[:, 0], kind="stable")
    C = C[order]
    ids, start = np.unique(C[:, 0], return_index=True)
    idx = {int(i): k for k, i in enumerate(P[:, 0])}
    pos_of_cand = np.array([idx[int(i)] for i in C[:, 0]])
    return P, C, pos_of_cand


class Net(torch.nn.Module):
    def __init__(self, h=128):
        super().__init__()
        self.acc = torch.nn.Linear(NODES * F, h)
        self.v1 = torch.nn.Linear(h + G, 32)
        self.v2 = torch.nn.Linear(32, 1)
        self.p1 = torch.nn.Linear(32 + 2 * F + 1, 32)
        self.p2 = torch.nn.Linear(32, 1)

    def forward(self, nodes, glob, cand_pos, cand_from, cand_to, cand_cap):
        h = torch.relu(self.acc(nodes.reshape(len(nodes), -1)))
        vh = torch.relu(self.v1(torch.cat([h, glob], 1)))
        value = self.v2(vh).squeeze(1)
        nf = nodes.reshape(len(nodes), NODES, F)
        fr = nf[cand_pos, cand_from]
        to = nf[cand_pos, cand_to]
        x = torch.cat([vh[cand_pos], fr, to, cand_cap.unsqueeze(1)], 1)
        logit = self.p2(torch.relu(self.p1(x))).squeeze(1)
        return value, logit


def targets(P, C, pos_of_cand, dark, tau, mix, final_w):
    ply = P[:, 2]
    a = np.select([ply < 60, ply < 160], [SLOPE[dark][0], SLOPE[dark][1]], SLOPE[dark][2])
    judge_p = 1 / (1 + np.exp(-a * np.clip(P[:, 6], -400, 400)))
    value_t = (1 - final_w) * judge_p + final_w * P[:, 7]
    soft = np.zeros(len(C))
    for k in np.unique(pos_of_cand):
        m = pos_of_cand == k
        s = C[m, 3] / tau
        e = np.exp(s - s.max())
        soft[m] = (1 - mix) * e / e.sum() + mix * C[m, 5]
    return value_t.astype(np.float32), soft.astype(np.float32)


def batches(P, C, pos_of_cand, value_t, soft, size, rng):
    order = rng.permutation(len(P))
    for b in range(0, len(P), size):
        sel = order[b:b + size]
        remap = -np.ones(len(P), dtype=np.int64)
        remap[sel] = np.arange(len(sel))
        cm = remap[pos_of_cand] >= 0
        yield (torch.from_numpy(P[sel, 8:8 + NODES * F]), torch.from_numpy(P[sel, 8 + NODES * F:]),
               torch.from_numpy(remap[pos_of_cand[cm]]), torch.from_numpy(C[cm, 1].astype(np.int64)),
               torch.from_numpy(C[cm, 2].astype(np.int64)), torch.from_numpy(C[cm, 6]),
               torch.from_numpy(value_t[sel]), torch.from_numpy(soft[cm]), torch.from_numpy(C[cm, 5]))


def losses(net, batch):
    nodes, glob, cp, cf, ct, cc, vt, st, best = batch
    value, logit = net(nodes, glob, cp, cf, ct, cc)
    vloss = torch.nn.functional.binary_cross_entropy_with_logits(value, vt)
    n = len(nodes)
    mx = torch.full((n,), -1e9).scatter_reduce(0, cp, logit, "amax")
    z = torch.zeros(n).scatter_add(0, cp, torch.exp(logit - mx[cp]))
    logp = logit - mx[cp] - torch.log(z[cp])
    ploss = -(torch.zeros(n).scatter_add(0, cp, st * logp)).mean()
    # top-1 / top-2 agreement with the judge's best move
    rank = torch.zeros(len(logit))
    best_logit = torch.full((n,), -1e9).scatter_reduce(0, cp, torch.where(best > 0, logit, torch.full_like(logit, -1e9)), "amax")
    above = torch.zeros(n).scatter_add(0, cp, (logit > best_logit[cp]).float())
    return vloss, ploss, (above < 1).float().mean(), (above < 2).float().mean()


def export(net, path):
    with open(path, "wb") as f:
        f.write(struct.pack("<iiiii", 0x4E455430, NODES, F, G, net.acc.out_features))
        for t in (net.acc.weight.T, net.acc.bias, net.v1.weight.T, net.v1.bias, net.v2.weight.T, net.v2.bias,
                  net.p1.weight.T, net.p1.bias, net.p2.weight.T, net.p2.bias):
            f.write(t.detach().contiguous().numpy().astype("<f4").tobytes())


def main():
    dark, prefix = int(sys.argv[1]), sys.argv[2]
    epochs = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    tau, mix, final_w = need("TAU"), need("MIX"), need("FINAL_W")
    torch.manual_seed(5)
    torch.set_num_threads(16)
    rng = np.random.default_rng(5)
    tr, dv = load("train", dark), load("dev", dark)
    t_tr, t_dv = targets(*tr, dark, tau, mix, final_w), targets(*dv, dark, tau, mix, final_w)
    net = Net()
    opt = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-5)
    for ep in range(epochs):
        net.train()
        for batch in batches(*tr, *t_tr, 256, rng):
            vl, pl, _, _ = losses(net, batch)
            opt.zero_grad(); (pl + vl).backward(); opt.step()
        net.eval()
        with torch.no_grad():
            agg = np.array([[float(x) for x in losses(net, b)] for b in batches(*dv, *t_dv, 2048, rng)])
        print(json.dumps(dict(epoch=ep, dev_value_bce=round(agg[:, 0].mean(), 4), dev_policy_ce=round(agg[:, 1].mean(), 4),
                              dev_top1_judge=round(agg[:, 2].mean(), 4), dev_top2_judge=round(agg[:, 3].mean(), 4))), flush=True)
    torch.save(net.state_dict(), prefix + ".pt")
    export(net, prefix + ".bin")


if __name__ == "__main__":
    main()

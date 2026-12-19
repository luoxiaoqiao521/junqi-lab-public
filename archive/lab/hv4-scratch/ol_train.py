"""OL0 (offline probe): does a value fit to game outcomes beat HV1's hand evaluation at predicting held-out results,
and does a true-identity auxiliary head help? Truth is a training label only; inputs are the mover's observation rows.
Arms: hand (logistic of HV1 hand eval, per phase), value (net, outcome only), aux (net, outcome + identity head),
resid (net learns a correction added to the frozen hand logistic; output starts at the hand baseline).
Train: split-0 games (g1, g3); early stopping on 10% of train games; evaluation on dev games h2 (split 1).
Writes per-dev-row losses to build/ol0/loss-<dark>-<arm>.npy (with game ids) and one JSON summary line on stdout.
Usage: ol_train.py <dark> <arm>   (config via env, required: OL_LAMBDA aux weight, OL_EPOCHS max epochs, OL_SEED,
OL_STOP early|fixed (fixed: exactly OL_EPOCHS epochs, keep the last state), OL_TRAIN comma-separated train dumps, OL_FRAC share of train games, OL_DEV comma-separated dev dirs, OL_TAG output tag)"""
import json
import os
import sys
import numpy as np
import torch
import torch.nn as nn

O = "D:/junqi-lab/build/ol0/"
NODES, F, G = 129, 24, 17
POS = 8 + NODES * F + G
RANKS = 12


def need(name):
    if name not in os.environ:
        raise SystemExit(f"missing config {name}")
    return float(os.environ[name])


def load(names):
    p = np.concatenate([np.fromfile(O + n + ".pos", "<f4").reshape(-1, POS) for n in names])
    t = np.concatenate([np.fromfile(O + n + ".truth", "<f4").reshape(-1, 1 + NODES) for n in names])
    assert (p[:, 0] == t[:, 0]).all()
    return p, t[:, 1:].astype(np.int64)


def phase(ply):
    return np.select([ply < 60, ply < 160], [0, 1], 2)


def bce(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


class Net(nn.Module):
    def __init__(self, aux):
        super().__init__()
        self.pos = nn.Parameter(torch.zeros(NODES, 32))
        self.node = nn.Sequential(nn.Linear(F + 32, 128), nn.ReLU(), nn.Linear(128, 128), nn.ReLU())
        self.trunk = nn.Sequential(nn.Linear(256 + G, 256), nn.ReLU(), nn.Linear(256, 128), nn.ReLU())
        self.value = nn.Linear(128, 1)
        self.ident = nn.Sequential(nn.Linear(128 + 128, 128), nn.ReLU(), nn.Linear(128, RANKS)) if aux else None

    def forward(self, x):
        b = x.shape[0]
        nodes = x[:, :NODES * F].view(b, NODES, F)
        h = self.node(torch.cat([nodes, self.pos.expand(b, -1, -1)], 2))
        ctx = self.trunk(torch.cat([h.mean(1), h.max(1).values, x[:, NODES * F:]], 1))
        ident = self.ident(torch.cat([h, ctx.unsqueeze(1).expand(-1, NODES, -1)], 2)) if self.ident is not None else None
        return self.value(ctx).squeeze(1), ident


def batches(n, size, rng):
    idx = rng.permutation(n)
    return [idx[i:i + size] for i in range(0, n, size)]


def run_net(arm, P, T, D, DT, dark, base_p=None, base_d=None):
    torch.manual_seed(int(need("OL_SEED")))
    torch.set_num_threads(16)
    lam, epochs = need("OL_LAMBDA"), int(need("OL_EPOCHS"))
    if os.environ.get("OL_STOP") not in ("early", "fixed"):
        raise SystemExit("missing config OL_STOP (early|fixed)")
    rng = np.random.default_rng(int(need("OL_SEED")))
    games = np.unique(P[:, 1])
    hold = np.isin(P[:, 1], rng.choice(games, len(games) // 10, replace=False))
    X, Y, TR = torch.from_numpy(P[:, 8:]), torch.from_numpy(P[:, 6]), torch.from_numpy(T)
    B = torch.from_numpy(base_p.astype(np.float32)) if base_p is not None else torch.zeros(len(P))
    BD = torch.from_numpy(base_d.astype(np.float32)) if base_d is not None else torch.zeros(len(D))
    net = Net(arm == "aux")
    if arm == "resid":  # start exactly at the hand baseline
        nn.init.zeros_(net.value.weight); nn.init.zeros_(net.value.bias)
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-4)
    tr_idx, va_idx = np.flatnonzero(~hold), np.flatnonzero(hold)

    def evaluate(Xe, Be):
        net.eval()
        with torch.no_grad():
            out = torch.cat([torch.sigmoid(net(Xe[i:i + 4096])[0] + Be[i:i + 4096]) for i in range(0, len(Xe), 4096)])
        net.train()
        return out.numpy()

    best, best_state, stale = 1e9, None, 0
    for ep in range(epochs):
        for bi in batches(len(tr_idx), 256, rng):
            b = tr_idx[bi]
            v, ident = net(X[b])
            loss = nn.functional.binary_cross_entropy_with_logits(v + B[b], Y[b])
            if ident is not None:
                lab = TR[b]
                mask = lab >= 0
                if mask.any():
                    loss = loss + lam * nn.functional.cross_entropy(ident[mask], lab[mask])
            opt.zero_grad()
            loss.backward()
            opt.step()
        va = bce(evaluate(X[va_idx], B[va_idx]), P[va_idx, 6]).mean()
        if os.environ["OL_STOP"] == "fixed":
            best, best_state = va, {k: v.clone() for k, v in net.state_dict().items()}
            continue
        if va < best - 1e-4:
            best, best_state, stale = va, {k: v.clone() for k, v in net.state_dict().items()}, 0
        else:
            stale += 1
            if stale >= 3:
                break
    net.load_state_dict(best_state)
    torch.save(best_state, f"D:/junqi-lab/data/derived/hv4/ol0-{dark}-{arm}-{os.environ['OL_TAG']}.pt")
    p = evaluate(torch.from_numpy(D[:, 8:]), BD)
    extra = {}
    if arm == "aux":  # identity log-loss on hidden dev pieces: aux head vs the belief rows already in the inputs
        net.eval()
        with torch.no_grad():
            nll, base, cnt = 0.0, 0.0, 0
            for i in range(0, len(D), 2048):
                xb = torch.from_numpy(D[i:i + 2048, 8:])
                lab = torch.from_numpy(DT[i:i + 2048])
                mask = lab >= 0
                logp = torch.log_softmax(net(xb)[1], 2)
                nll += -logp[mask].gather(1, lab[mask].unsqueeze(1)).sum().item()
                rows = xb[:, :NODES * F].view(-1, NODES, F)[:, :, 4:4 + RANKS]
                base += -torch.log(rows[mask].gather(1, lab[mask].unsqueeze(1)).clamp_min(1e-6)).sum().item()
                cnt += int(mask.sum())
        extra = dict(ident_nll=round(nll / cnt, 4), belief_nll=round(base / cnt, 4), hidden=cnt)
    return p, dict(epochs=ep + 1, holdout_loss=round(float(best), 4), **extra)


def run_hand(P, D):
    """Logistic of HV1's hand eval with a slope and intercept per phase, fit on train rows."""
    p, lp, ld = np.zeros(len(D)), np.zeros(len(P)), np.zeros(len(D))
    for ph in range(3):
        m, md = phase(P[:, 2]) == ph, phase(D[:, 2]) == ph
        x, y = torch.from_numpy(P[m, 5].astype(np.float64)), torch.from_numpy(P[m, 6].astype(np.float64))
        w = torch.zeros(2, dtype=torch.float64, requires_grad=True)
        opt = torch.optim.LBFGS([w], max_iter=200)

        def closure():
            opt.zero_grad()
            loss = nn.functional.binary_cross_entropy_with_logits(w[0] * x / 100 + w[1], y)
            loss.backward()
            return loss
        opt.step(closure)
        with torch.no_grad():
            lp[m] = (w[0] * x / 100 + w[1]).numpy()
            ld[md] = (w[0] * torch.from_numpy(D[md, 5].astype(np.float64)) / 100 + w[1]).numpy()
        p[md] = 1 / (1 + np.exp(-ld[md]))
    return p, {}, lp, ld


def main():
    dark, arm = int(sys.argv[1]), sys.argv[2]
    P, T = load([f"{n}-{dark}" for n in os.environ["OL_TRAIN"].split(",")])
    frac = need("OL_FRAC")
    games = np.unique(P[:, 1])
    keep = np.isin(P[:, 1], np.random.default_rng(3).permutation(games)[:int(round(len(games) * frac))])
    P, T = P[keep], T[keep]
    D, DT = load([f"{d}-{dark}" for d in os.environ["OL_DEV"].split(",")])
    p, extra, lp, ld = run_hand(P, D)
    if arm != "hand":
        p, extra = run_net(arm, P, T, D, DT, dark, *((lp, ld) if arm == "resid" else (None, None)))
    loss = bce(p, D[:, 6])
    tag = os.environ["OL_TAG"]
    np.save(f"{O}loss-{dark}-{arm}-{tag}.npy", np.stack([D[:, 1], D[:, 2], D[:, 6], loss, p]))
    print(json.dumps(dict(dark=dark, arm=arm, tag=tag, frac=frac, train_games=len(np.unique(P[:, 1])),
                          train_rows=len(P), dev_rows=len(D), dev_loss=round(float(loss.mean()), 4), **extra)))


if __name__ == "__main__":
    main()

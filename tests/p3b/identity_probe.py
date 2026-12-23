"""How much does a policy network already know about hidden pieces? Frozen encoder + small read-out, human games.

usage: identity_probe.py <checkpoint> [--games 1500] [--per-game 8]   (env as for info_value.py)
Positions of human games (training split to fit, held-out games to score). For every living piece of the other three seats whose kind is
still open to the mover, the read-out predicts the kind from the network's own cell token; impossible kinds are masked. Reported in bits
per piece on held-out games (lower is better), enemies and partner apart, SE clustered by game:
  rules     candidates weighted by that seat's remaining stock (what the rules alone say)
  habits    rules x how often humans put each kind on the starting square of the piece (fitted on training games)
  linear    linear read-out of the frozen token;  mlp: one hidden layer
A read-out much better than habits means the network has learned to read behaviour; no better means that knowledge is missing.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

DEV = "cuda"


def collect(pol, games, per_game, seed):
    import torch
    from junqi import CELLS, PASS_ACTION, SEATS, judge, transform_action
    from junqi.agent import four_dark_batch_policy_inputs, pad_legal, select_rows, tensor_observation
    from junqi.agent import _four_dark_mirror
    perm = np.asarray(_four_dark_mirror()[0][:CELLS])        # these games run counterclockwise: model cell -> canonical cell
    rng = np.random.default_rng(seed)
    rot = np.array([[int(transform_action(c * CELLS + (c + 1) % CELLS, s)) // CELLS for c in range(CELLS)] for s in range(SEATS)])
    states, truth, start, gid = [], [], [], []
    for gi, h in enumerate(games):
        n = len(h["actions"])
        want = set(rng.choice(np.arange(8, n), min(per_game, n - 8), replace=False).tolist()) if n > 16 else set()
        g = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=-1)
        b, uid = judge.snapshot(g)["board"].copy(), np.arange(CELLS)
        for ply, a in enumerate(h["actions"]):
            if ply in want and not g.done:
                states.append(judge.replay(**judge.record(g))); truth.append(b.copy()); start.append(uid.copy()); gid.append(gi)
            a, m = int(a), int(g.turn)
            g.step(a)
            nb = judge.snapshot(g)["board"].copy()
            if a < PASS_ACTION:
                s, d = a // CELLS, a % CELLS
                if nb[d, 0] == b[s, 0] and nb[d, 1] == b[s, 1]:
                    uid[d] = uid[s]
            b = nb
    X, K, S, I, Z, O, G, Q, Y, C = [], [], [], [], [], [], [], [], [], []
    for lo in range(0, len(states), 512):
        part = states[lo:lo + 512]
        batch = judge.batch_from_games(part)
        obs = batch.observe(history_limit=pol.history_length, canonical=True)
        ids, off = batch.legal_actions(canonical=True)
        rows, rid, roff = select_rows(obs, ids, off, np.arange(len(part)))
        inp, _ = four_dark_batch_policy_inputs(rows, rid, -1)
        t = {k: v.to(DEV) for k, v in tensor_observation(inp, "cpu", include_capture_counts=True).items()}
        with torch.inference_mode(), torch.autocast("cuda", torch.bfloat16, enabled=DEV == "cuda"):
            tok = pol.model._encode(t)[:, 1:].float()
        sup, own = np.asarray(inp["piece_support"]).astype(np.int64), np.asarray(inp["cells"])[:, :, 1]
        inv = np.asarray(rows["remaining_inventory"])        # [row, relative seat, kind], not mirrored
        for i in range(len(part)):
            seat = int(part[i].turn)
            cab = rot[seat][perm]                         # model cell -> absolute cell
            tr, un = truth[lo + i][cab], start[lo + i][cab]
            c = np.flatnonzero((tr[:, 0] >= 0) & (tr[:, 0] != seat) & ((sup[i] & (sup[i] - 1)) != 0))
            assert all(sup[i][x] >> tr[x, 1] & 1 for x in c)  # the truth is always among the candidates
            rel = (tr[c, 0] - seat) % 4
            X.append(tok[i][torch.as_tensor(c, device=DEV)].half().cpu()); K.append(tr[c, 1]); S.append(sup[i][c]); O.append(rel)
            I.append(inv[i][rel]); Z.append(un[c] % 30); G.append(np.full(len(c), gid[lo + i]))
            Q.append(np.full(len(c), lo + i)); C.append(cab[c]); Y.append(np.full(len(c), int(part[i].ply)))
    import torch as T
    return dict(x=T.cat(X), k=np.concatenate(K), s=np.concatenate(S), inv=np.concatenate(I).astype(float), z=np.concatenate(Z),
                rel=np.concatenate(O), g=np.concatenate(G), pos=np.concatenate(Q), ply=np.concatenate(Y), cell=np.concatenate(C))


def together(P, D):
    """Fit all open pieces of one seat together: the expected number of each kind must match the seat's remaining stock. Dead pieces of
    unknown kind also use up stock, so they take part as extra rows."""
    out = P.copy()
    key = D["pos"] * 4 + D["rel"]
    order = np.argsort(key, kind="stable")
    for r in np.split(order, np.flatnonzero(np.diff(key[order])) + 1):
        inv = D["inv"][r[0]]
        dead = max(0.0, inv.sum() - len(r))
        W = np.vstack([P[r], inv / max(inv.sum(), 1)]) + 1e-9 * (np.vstack([P[r], inv]) > 0)
        size = np.r_[np.ones(len(r)), dead]
        for _ in range(40):
            W *= inv / np.maximum(W.sum(0), 1e-12)
            W *= (size / np.maximum(W.sum(1), 1e-12))[:, None]
        out[r] = W[:-1] / np.maximum(W[:-1].sum(1, keepdims=True), 1e-12)
    return out


GROUP = np.array([0, 1, 1, 1, 2, 2, 3, 3, 3, 4, 5, 6])  # engineer | small | middle | division and up | mine | bomb | flag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint")
    ap.add_argument("--games", type=int, default=1500)
    ap.add_argument("--per-game", type=int, default=8)
    ap.add_argument("--dump", help="save the held-out predictions per piece (npz)")
    ap.add_argument("--save", help="save the fitted read-out for guess_sampler.py (npz)")
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    global DEV
    DEV = a.device
    import torch
    import torch.nn.functional as F
    import human_games
    from junqi.agent import CheckpointPolicy
    t0 = time.time()
    pol = CheckpointPolicy(a.checkpoint, DEV, True, temperature=0.0, precision="bf16" if DEV == "cuda" else "fp32")
    tr, ev = human_games.load("train"), human_games.load("eval")
    pick = np.random.default_rng(0).permutation(len(tr))[:a.games]
    A, E = collect(pol, [tr[i] for i in pick], a.per_game, 1), collect(pol, ev, a.per_game, 2)
    mask = lambda D: ((D["s"][:, None] >> np.arange(12)) & 1).astype(bool)
    habit = np.stack([np.bincount(A["z"][A["k"] == k], minlength=30) for k in range(12)], 1) + 0.5
    every = np.bincount(A["k"], minlength=12) + 0.5

    def rules(D, h=None):
        w = mask(D) * np.maximum(D["inv"], 1e-3)
        if h is not None:
            w = w * (h[D["z"]] / h[D["z"]].sum(1, keepdims=True)) / (every / every.sum())
        return w / w.sum(1, keepdims=True)
    P = dict(rules=rules(E), habits=rules(E, habit))
    base = lambda D: torch.as_tensor(np.log(np.maximum(rules(D, habit), 1e-6)), dtype=torch.float32, device=DEV)
    Xa, Xe, ya = A["x"].float().to(DEV), E["x"].float().to(DEV), torch.as_tensor(A["k"], device=DEV).long()
    mu, sd = Xa.mean(0), Xa.std(0) + 1e-4
    Xa, Xe, Ma, Me = (Xa - mu) / sd, (Xe - mu) / sd, torch.as_tensor(mask(A), device=DEV), torch.as_tensor(mask(E), device=DEV)
    fold = torch.as_tensor(A["g"] % 10 == 0, device=DEV)
    for name, hidden in (("linear", 0), ("mlp", 256)):
        torch.manual_seed(0)
        net = (torch.nn.Linear(Xa.shape[1], 12) if not hidden else torch.nn.Sequential(torch.nn.Linear(Xa.shape[1], hidden), torch.nn.ReLU(), torch.nn.Dropout(.2), torch.nn.Linear(hidden, 12))).to(DEV)
        torch.nn.init.zeros_((net if not hidden else net[-1]).weight)
        opt, Ba, best = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=1e-2), base(A), (9e9, None)
        fit = torch.nonzero(~fold)[:, 0]
        for epoch in range(12):
            net.train()
            for j in fit[torch.randperm(len(fit), device=DEV)].split(4096):
                loss = F.cross_entropy((net(Xa[j]) + Ba[j]).masked_fill(~Ma[j], -1e9), ya[j])
                opt.zero_grad(); loss.backward(); opt.step()
            net.eval()
            with torch.no_grad():
                v = F.cross_entropy((net(Xa[fold]) + Ba[fold]).masked_fill(~Ma[fold], -1e9), ya[fold]).item()
                if v < best[0]:
                    best_state = {k: x.detach().clone() for k, x in net.state_dict().items()}
                    best = (v, (net(Xe) + base(E)).masked_fill(~Me, -1e9).softmax(1).cpu().numpy())
        P[name] = best[1]
        if a.save and hidden:
            np.savez(a.save, mu=mu.cpu().numpy(), sd=sd.cpu().numpy(), habit=habit, every=every, checkpoint=a.checkpoint,
                     **{k.replace(".", "_"): v.cpu().numpy() for k, v in best_state.items()})
    P["fitted together"] = together(P["mlp"], E)
    if a.dump:
        np.savez(a.dump, mlp=P["mlp"], habits=P["habits"], **{k: v for k, v in E.items() if k != "x"})
    foe = E["rel"] % 2 == 1
    print("enemies by stage: bits | exact kind right | role right (engineer, small, middle, big, mine, bomb, flag) | sure (>= 80%) of the role: share, right")
    for lo, hi in ((8, 60), (60, 130), (130, 200), (200, 300), (300, 9999)):
        u = foe & (E["ply"] >= lo) & (E["ply"] < hi)
        for n in ("habits", "mlp", "fitted together"):
            p, k = P[n][u], E["k"][u]
            role = np.stack([p[:, GROUP == r].sum(1) for r in range(7)], 1)
            sure = role.max(1) >= .8
            print(f"  ply {lo}-{hi} {n:<16} n {u.sum():6d} | {-np.log2(np.maximum(p[np.arange(len(p)), k], 1e-9)).mean():.2f} | {(p.argmax(1) == k).mean():.2f} | {(role.argmax(1) == GROUP[k]).mean():.2f} | {sure.mean():.2f}, {(role.argmax(1) == GROUP[k])[sure].mean() if sure.any() else 0:.2f}")
    top = foe & (E["k"] >= 6) & (E["k"] <= 8)
    print("true marshal, corps, division pieces: share given >= 50% to 'division and up', by stage:", [round(float((P["fitted together"][top & (E["ply"] >= lo) & (E["ply"] < hi)][:, 6:9].sum(1) >= .5).mean()), 2) for lo, hi in ((8, 60), (60, 130), (130, 200), (200, 9999))])
    boot = np.random.default_rng(0).integers(len(ev), size=(500, len(ev)))
    out = dict(checkpoint=a.checkpoint, fit_pieces=len(A["k"]), scored_pieces=len(E["k"]), seconds=round(time.time() - t0))
    for who, use in (("enemies", E["rel"] % 2 == 1), ("partner", E["rel"] == 2)):
        out[who] = {}
        for n, p in P.items():
            b = -np.log2(np.maximum(p[np.arange(len(p)), E["k"]], 1e-9))
            s, c = np.bincount(E["g"][use], b[use], len(ev)), np.bincount(E["g"][use], minlength=len(ev))
            out[who][n] = [round(float(b[use].mean()), 3), round(float((s[boot].sum(1) / c[boot].sum(1)).std()), 3), f"top1 {(p.argmax(1) == E['k'])[use].mean():.3f}"]
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

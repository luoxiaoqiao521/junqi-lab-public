"""P3B-0B: DeepJunqi AtaraxosMoveNet (Apache-2.0 structure, our own random init) training-step speed on DirectML.
Measures fwd+bwd+AdamW (lerp-free) steps/s and positions/s for given depth x width, CPU fallbacks (warnings), and
CPU-vs-DML agreement on one batch. Positions come from random play on random layouts (DeepJunqi referee).
Labels are synthetic (random legal move, random outcome): this is a speed/numerics probe, not training.

  bench0b.py <depth> <width> [--batch 256] [--steps 30] [--positions 2048]
Run with build/venv-train python. Prints one JSON line.
"""
import argparse
import json
import sys
import time
import warnings

import numpy as np
import torch

Q = "D:/junqi-lab/build/quarantine/deepjunqi"
sys.path[:0] = [Q + "/build", Q + "/src/DeepJunqi-main/src"]
sys.path.insert(0, "D:/junqi-lab/tests/b9")
from junqi import judge  # noqa: E402
from junqi.agent import four_dark_policy_inputs  # noqa: E402
from junqi.networks import AtaraxosMoveNet  # noqa: E402
from train0 import AdamW  # noqa: E402  lerp-free AdamW (DirectML has no aten::lerp)

H = 64


def dml_compat():
    """DirectML scatter cannot build one_hot; replace it with an equivalent comparison (same values, int64)."""
    def one_hot(t, num_classes=-1):
        n = int(t.max()) + 1 if num_classes < 0 else num_classes
        return (t.unsqueeze(-1) == torch.arange(n, device=t.device)).float()  # float: only concatenated/multiplied
    torch.nn.functional.one_hot = one_hot


dml_compat()


def positions(n, seed):
    rng = np.random.default_rng(seed)
    out, g, k = [], None, 0
    while len(out) < n:
        if g is None or g.done:
            g = judge.game_from_layouts(judge.random_layouts(seed * 100000 + k), first=int(rng.integers(4)), direction=1)
            k += 1
        try:
            view, acts, _ = four_dark_policy_inputs(g, H)
        except Exception:
            g = None
            continue
        if len(acts) == 0:
            g = None
            continue
        out.append(({kk: np.asarray(v) for kk, v in view.items()}, np.asarray(acts, np.int64)))
        try:
            g.step(int(acts[rng.integers(len(acts))]), canonical=True)
        except Exception:
            g = None
        if rng.random() < 0.003:  # vary game phase
            g = None
    return out


_TWINS = {}


def board_features(obs_cpu):
    """Parameter-free board features (AtaraxosMoveNet._features) on the CPU: DirectML lacks the bitwise ops.
    One parameter-free twin per history length (64 for our nets, 256 for DeepJunqi gen18118)."""
    h = int(obs_cpu["history"].shape[1])
    if h not in _TWINS:
        _TWINS[h] = AtaraxosMoveNet(width=8, depth=1, heads=1, history_length=h, use_capture_counts=True)
    with torch.no_grad():
        return _TWINS[h]._features(obs_cpu).float()


def use_cpu_features(net):
    net._features = lambda obs: obs["_board"]


def collate(rows, dev):
    a = max(len(r[1]) for r in rows)
    legal = np.full((len(rows), a), -1, np.int64)
    for i, (_, acts) in enumerate(rows):
        legal[i, :len(acts)] = acts
    obs = {}
    cpu = {k: torch.from_numpy(np.stack([r[0][k] for r in rows])) for k in rows[0][0]}
    obs["_board"] = board_features(cpu).to(dev)
    for k in rows[0][0]:
        x = np.stack([r[0][k] for r in rows])
        if x.dtype in (np.uint16, np.int16, np.int32):  # DirectML: no UInt16, int32 slicing/division fails; model casts anyway
            x = x.astype(np.int64)
        if k == "global":
            x = x.astype(np.float32)  # DirectML: mixed int64/float concat before the value projection fails
        obs[k] = torch.from_numpy(x).to(dev)
    return obs, torch.from_numpy(legal).to(dev)


def loss_fn(net, obs, legal, tgt, out_tgt, dev):
    logits, outcome = net(obs, legal, return_outcome_logits=True)
    lp = torch.log_softmax(logits, -1).masked_fill(legal < 0, 0.0)  # padded slots are -inf: avoid 0 * -inf
    pick = (lp * torch.nn.functional.one_hot(tgt, legal.shape[1]).float().to(dev)).sum(-1)
    lo = torch.log_softmax(outcome, -1)
    po = (lo * torch.nn.functional.one_hot(out_tgt, 3).float().to(dev)).sum(-1)
    return -(pick.mean() + po.mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("depth", type=int)
    ap.add_argument("width", type=int)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--steps", type=int, default=30)
    ap.add_argument("--positions", type=int, default=2048)
    a = ap.parse_args()
    torch.manual_seed(1)
    torch.set_num_threads(4)
    torch.backends.mha.set_fastpath_enabled(False)
    import torch_directml
    dml = torch_directml.device()
    t0 = time.time()
    rows = positions(a.positions, 1)
    gen_s = time.time() - t0
    rng = np.random.default_rng(2)
    batches = []
    for i in range(0, len(rows) - a.batch + 1, a.batch):
        rs = rows[i:i + a.batch]
        tgt = torch.tensor([int(rng.integers(len(r[1]))) for r in rs])
        out_tgt = torch.from_numpy(rng.integers(0, 3, len(rs)))
        batches.append((rs, tgt, out_tgt))
    cpu_net = AtaraxosMoveNet(width=a.width, depth=a.depth, heads=8, history_length=H, use_capture_counts=True)
    cpu_net.phase_scale = cpu_net.phase_scale.float()  # int32 buffer division fails on DirectML; same values
    params = sum(p.numel() for p in cpu_net.parameters())
    # agreement on one batch: same weights, CPU vs DML forward loss
    rs, tgt, out_tgt = batches[0]
    obs_c, leg_c = collate(rs, "cpu")
    use_cpu_features(cpu_net)
    with torch.no_grad():
        l_cpu = float(loss_fn(cpu_net.eval(), obs_c, leg_c, tgt, out_tgt, "cpu"))
    use_cpu_features(cpu_net)
    net = cpu_net.to(dml).train()
    obs_d, leg_d = collate(rs, dml)
    caught = []
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        with torch.no_grad():
            l_dml = float(loss_fn(net.eval(), obs_d, leg_d, tgt.to(dml), out_tgt.to(dml), dml))
        net.train()
        opt = AdamW(net.parameters(), 3e-4)
        pre = [collate(b[0], dml) + (b[1].to(dml), b[2].to(dml)) for b in batches]
        # warm-up
        for obs, leg, tg, ot in pre[:2]:
            loss = loss_fn(net, obs, leg, tg, ot, dml)
            opt.zero_grad(); loss.backward(); opt.step(3e-4)
        float(loss)
        t1 = time.time()
        n = 0
        while n < a.steps:
            obs, leg, tg, ot = pre[n % len(pre)]
            loss = loss_fn(net, obs, leg, tg, ot, dml)
            opt.zero_grad(); loss.backward(); opt.step(3e-4)
            n += 1
        final = float(loss)  # sync
        dt = time.time() - t1
        caught = sorted({str(x.message)[:160] for x in w if "fall" in str(x.message).lower() or "cpu" in str(x.message).lower()})
    print(json.dumps(dict(stage="P3B-0B", depth=a.depth, width=a.width, params=params, batch=a.batch, steps=n,
                          steps_per_s=round(n / dt, 2), positions_per_s=round(n * a.batch / dt, 1),
                          loss_cpu=round(l_cpu, 5), loss_dml=round(l_dml, 5), agree=abs(l_cpu - l_dml) < 1e-3,
                          final_loss=round(final, 4), fallback_warnings=caught, gen_positions_s=round(gen_s, 1))), flush=True)


if __name__ == "__main__":
    main()

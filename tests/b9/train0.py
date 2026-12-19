"""B9 step 0 (tests/b9/DESIGN.md): joint belief transformer trained on B7's own raw data and splits.
Labels come from build/b7/raw/*.y (written by the referee unit tests/b7/fie/dump.cpp); the model reads only the
public arrays. Output: per-piece NLL on cal (model selection) and h6 (reported once), and the gain over the HV3
column already in the inputs (B7 a01vote reference on h6: +0.0598 per piece, HV3 1.6204 -> about 1.5606).

  train0.py <arm> <out_dir> [--epochs N] [--layers L] [--width D] [--limit ROOTS]
     arm: enc = self-attention over the 75 hidden slots, independent softmax per slot (structure, no decoding)
          mlp = per-slot MLP on the same inputs (no attention: the B7-like reference on identical data)
GPU via DirectML; lerp-free AdamW; fixed seeds. Aggregates only in the output."""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch

RAW = Path("D:/junqi-lab/build/b7/raw")
sys.path.insert(0, "D:/junqi-lab/tests/b7/fie")
from nets import project  # noqa: E402  B7 full-seat Sinkhorn projection onto the fixed stock
from tape import rank_bases  # noqa: E402  B7 base: HV3 on hidden rows, public masks on the rest
STOCK = torch.tensor([1, 3, 2, 3, 3, 3, 2, 2, 2, 2, 1, 1], dtype=torch.float32)
TRAIN = ["tr04", "tr12", "tr2", "tr3", "tr4"]
DT = np.dtype([("info", "<i2", (100, 8)), ("live", "<f4", (75, 320))])
SLOTS = 75
RANKS = 12


def load(name, limit=None):
    """Public arrays and labels for one raw part, kept in RAM as float16 (live) / int16 (info)."""
    x = np.memmap(RAW / f"{name}.x", mode="r", dtype=DT)
    y = np.fromfile(RAW / f"{name}.y", "i1").reshape(-1, SLOTS)
    n = len(x) if limit is None else min(limit, len(x))
    live = np.empty((n, SLOTS, 320), np.float16)
    info = np.empty((n, SLOTS, 8), np.int16)
    base = np.empty((n, SLOTS, RANKS), np.float32)
    for i in range(0, n, 2048):
        s = slice(i, min(n, i + 2048))
        rows = x[s]
        live[s] = rows["live"]
        info[s] = rows["info"][:, :SLOTS]
        h, al = masks(info[s])
        base[s] = rank_bases(info[s], rows["live"], h, al, STOCK)  # float32 source: B7's sum checks hold
    return dict(live=live, info=info, y=y[:n].astype(np.int64), base=base)


def masks(info):
    """hidden-and-alive slots (as tests/b7/fie/recover.py) and the allowed-rank bitmask per slot."""
    hidden = (info[..., 0] >= 0) & (info[..., 4] < 0)
    allowed = ((info[..., 2:3].astype(np.int64) >> np.arange(RANKS)) & 1).astype(bool)
    return hidden, allowed


class AdamW:
    """AdamW without aten::lerp (not on DirectML); same update as torch.optim.AdamW."""
    def __init__(self, ps, lr, b1=.9, b2=.999, eps=1e-8, wd=.01):
        self.ps, self.lr, self.b1, self.b2, self.eps, self.wd, self.t = list(ps), lr, b1, b2, eps, wd, 0
        self.m = [torch.zeros_like(p) for p in self.ps]
        self.v = [torch.zeros_like(p) for p in self.ps]

    def zero_grad(self):
        for p in self.ps:
            p.grad = None

    @torch.no_grad()
    def step(self, lr):
        self.t += 1
        c1, c2 = 1 - self.b1 ** self.t, 1 - self.b2 ** self.t
        for p, m, v in zip(self.ps, self.m, self.v):
            if p.grad is None:
                continue
            g = p.grad
            p.mul_(1 - lr * self.wd)
            m.mul_(self.b1).add_(g, alpha=1 - self.b1)
            v.mul_(self.b2).addcmul_(g, g, value=1 - self.b2)
            p.addcdiv_(m, (v / c2).sqrt_().add_(self.eps), value=-lr / c1)


class Net(torch.nn.Module):
    """Logits = log p_HV3 (input column 0:12) + learned correction, masked to allowed ranks."""
    def __init__(self, arm, width, layers, mean, std, dropout=0.1, steps=0):
        super().__init__()
        self.arm, self.steps = arm, steps
        self.register_buffer("mean", torch.tensor(mean, dtype=torch.float32))
        self.register_buffer("std", torch.tensor(std, dtype=torch.float32))
        self.inp = torch.nn.Linear(320 + 8, width)
        self.slot = torch.nn.Embedding(SLOTS, width)
        if arm == "enc":
            layer = torch.nn.TransformerEncoderLayer(width, 8, 4 * width, dropout=dropout, batch_first=True, norm_first=True)
            self.body = torch.nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)
        else:
            self.body = torch.nn.Sequential(*[m for _ in range(layers) for m in (torch.nn.Linear(width, width), torch.nn.GELU())])
        self.register_buffer("stock", STOCK.clone())
        self.head = torch.nn.Linear(width, RANKS)
        torch.nn.init.zeros_(self.head.weight)
        torch.nn.init.zeros_(self.head.bias)

    def forward(self, live, info, hidden, allowed, base=None):
        x = torch.cat([(live - self.mean) / self.std, info / 64.0], -1)
        h = self.inp(x) + self.slot.weight
        h = self.body(h, src_key_padding_mask=~hidden) if self.arm == "enc" else self.body(h)
        if self.steps:
            # bounded shift (B7), then project the full seat onto the stock; returns log-probabilities
            q = project(base, 4.0 * torch.tanh(self.head(h) / 4.0), self.stock, self.steps)
            return torch.log(q.clamp_min(1e-12)).masked_fill(~allowed, -1e9)
        prior = torch.log(live[..., :RANKS].clamp_min(1e-6))
        logits = prior + self.head(h)
        return logits.masked_fill(~allowed, -1e9)


def batches(data, idx, bs, dev):
    for i in range(0, len(idx), bs):
        j = idx[i:i + bs]
        info = data["info"][j]
        hidden, allowed = masks(info)
        hidden_t = torch.from_numpy(hidden)
        # every root keeps at least one attended slot (padding mask must not be all-true)
        yield (torch.from_numpy(data["live"][j].astype(np.float32)).to(dev), torch.from_numpy(info.astype(np.float32)).to(dev),
               hidden_t.to(dev), torch.from_numpy(allowed).to(dev), torch.from_numpy(data["y"][j]).to(dev), hidden_t,
               torch.from_numpy(data["base"][j]).to(dev))


def nll(net, data, dev, bs=256):
    """Per-piece NLL of the model and of the HV3 input column over hidden live slots."""
    net.eval()
    tot = base = 0.0
    count = 0
    with torch.no_grad():
        for live, info, hidden, allowed, y, hcpu, b0 in batches(data, np.arange(len(data["y"])), bs, dev):
            if not hcpu.any():
                continue
            lp = torch.log_softmax(net(live, info, hidden | ~hidden.any(1, keepdim=True), allowed, b0), -1).cpu()
            yy = y.cpu().clamp_min(0)
            pick = lp.gather(-1, yy[..., None])[..., 0]
            prior = torch.log(live[..., :RANKS].float().cpu().clamp_min(1e-6)).gather(-1, yy[..., None])[..., 0]
            tot -= float(pick[hcpu].sum())
            base -= float(prior[hcpu].sum())
            count += int(hcpu.sum())
    net.train()
    return tot / count, base / count, count


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arm", choices=["enc", "mlp"])
    ap.add_argument("out")
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--layers", type=int, default=4)
    ap.add_argument("--width", type=int, default=256)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--bs", type=int, default=128)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--dropout", type=float, default=0.1)
    ap.add_argument("--wd", type=float, default=0.01)
    ap.add_argument("--project", type=int, default=0, help="Sinkhorn steps onto the stock (B7 uses 12); 0 = off")
    a = ap.parse_args()
    torch.manual_seed(20261219)
    np.random.seed(20261219)
    torch.set_num_threads(4)
    torch.backends.mha.set_fastpath_enabled(False)
    if a.cpu:
        dev = torch.device("cpu")
    else:
        import torch_directml
        dev = torch_directml.device()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    parts = [load(p, a.limit) for p in TRAIN]
    tr = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    del parts
    cal, h6 = load("cal", a.limit), load("h6", a.limit)
    sample = tr["live"][::max(1, len(tr["live"]) // 4000)].astype(np.float32).reshape(-1, 320)
    mean, std = sample.mean(0), sample.std(0) + 1e-3
    print(json.dumps(dict(stage="loaded", roots=len(tr["y"]), cal=len(cal["y"]), h6=len(h6["y"]), seconds=round(time.time() - t0))), flush=True)
    net = Net(a.arm, a.width, a.layers, mean, std, a.dropout, a.project).to(dev)
    params = sum(p.numel() for p in net.parameters())
    opt = AdamW(net.parameters(), a.lr, wd=a.wd)
    steps = a.epochs * math.ceil(len(tr["y"]) / a.bs)
    step = 0
    best = (math.inf, None)
    log = []
    for ep in range(a.epochs):
        order = np.random.permutation(len(tr["y"]))
        t1 = time.time()
        run = 0.0
        nb = 0
        for live, info, hidden, allowed, y, hcpu, base in batches(tr, order, a.bs, dev):
            if not hcpu.any():
                continue
            lr = a.lr * min(1.0, (step + 1) / 300) * 0.5 * (1 + math.cos(math.pi * step / steps))
            logits = net(live, info, hidden | ~hidden.any(1, keepdim=True), allowed, base)
            lp = torch.log_softmax(logits, -1)
            onehot = torch.nn.functional.one_hot(y.cpu().clamp_min(0), RANKS).float().to(dev)  # built on CPU: DML has no partial scatter
            pick = (lp * onehot).sum(-1)
            hf = hidden.float()
            loss = -(pick * hf).sum() / hf.sum()
            opt.zero_grad()
            loss.backward()
            opt.step(lr)
            step += 1
            nb += 1
            if nb % 100 == 0:
                run = float(loss)
        c, cb, _ = nll(net, cal, dev)
        row = dict(epoch=ep + 1, train_last=round(run, 4), cal=round(c, 5), cal_hv3=round(cb, 5), cal_gain=round(cb - c, 5),
                   seconds=round(time.time() - t1))
        log.append(row)
        print(json.dumps(row), flush=True)
        if c < best[0]:
            best = (c, {k: v.detach().cpu().clone() for k, v in net.state_dict().items()})
    net.load_state_dict(best[1])
    h, hb, n = nll(net, h6, dev)
    rep = dict(arm=a.arm, project=a.project, dropout=a.dropout, wd=a.wd, layers=a.layers, width=a.width, params=params, epochs=a.epochs, lr=a.lr, bs=a.bs, limit=a.limit,
               train_roots=len(tr["y"]), best_cal=round(best[0], 5), h6=round(h, 5), h6_hv3=round(hb, 5),
               h6_gain_vs_hv3=round(hb - h, 5), b7_h6_gain_vs_hv3=0.05978, h6_gain_vs_b7=round(hb - h - 0.05978, 5),
               h6_pieces=n, log=log, minutes=round((time.time() - t0) / 60, 1))
    torch.save(best[1], out / "model.pt")
    (out / "report.json").write_text(json.dumps(rep, indent=1) + "\n")
    print(json.dumps({k: v for k, v in rep.items() if k != "log"}), flush=True)


if __name__ == "__main__":
    main()

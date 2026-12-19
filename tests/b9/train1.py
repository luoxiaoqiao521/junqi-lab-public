"""B9 step 0b: the same transformer on B7's own cached inputs (build/b7/cache/<schema>/<part>: x 566 features, 75x75 edge
log-prior, base p, live mask), so the comparison with B7 a01vote isolates architecture (attention depth/width) from inputs.
Edges enter every layer as an additive attention bias (scaled per layer). Labels: build/b7/raw/<part>.y (referee dump).

  train1.py <out_dir> [--project 12] [--epochs N] [--layers L] [--width D] [--limit ROOTS]
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train0 import AdamW, STOCK, project  # noqa: E402

CACHE = Path("D:/junqi-lab/build/b7/cache/fed6f7b67bdda1a3-b1a218ceec632cbb")
RAW = Path("D:/junqi-lab/build/b7/raw")
TRAIN = ["tr04", "tr12", "tr2", "tr3", "tr4"]
SLOTS, RANKS = 75, 12


def library_rows(name):
    """League part rows from games whose four layouts are all random library deals (mode 0, no fixed ids).
    Chooser games (all four seats from ~189 rows, each reused 100+ times) and E5 fixed rows invite layout memorisation."""
    import struct
    keys = np.load(CACHE / name / "keys.npy", mmap_mode="r")
    keep = {}
    for g in np.unique(keys[:, 0]):
        with open(f"D:/junqi-lab/data/derived/fw1/lc1/g-{int(g)}.bin", "rb") as f:
            h = struct.unpack("15i", f.read(60))  # header only: mode and layout ids, no labels
        keep[int(g)] = h[5] == 0 and all(i < 0 for i in h[6:10])
    return np.flatnonzero([keep[int(g)] for g in keys[:, 0]])


def load(name, limit=None, rows=None):
    d = CACHE / name
    y = np.fromfile(RAW / f"{name}.y", "i1").reshape(-1, SLOTS)
    xm = np.load(d / "x.npy", mmap_mode="r")
    assert len(xm) == len(y), (name, len(xm), len(y))
    if rows is None:
        rows = np.arange(len(y))
    rows = rows if limit is None else rows[:limit]
    n = len(rows)
    x = np.empty((n, SLOTS, xm.shape[2]), np.float16)
    for i in range(0, n, 1024):
        x[i:i + 1024] = xm[rows[i:i + 1024]]
    edge = np.load(d / "edge.npy", mmap_mode="r")[rows].astype(np.float16)
    p = np.load(d / "p.npy", mmap_mode="r")[rows].astype(np.float32)
    live = np.load(d / "live.npy", mmap_mode="r")[rows].copy()
    y = y[rows]
    st = np.load(d / "stats.npz")
    return dict(x=x, edge=edge, p=p, live=live, y=y.astype(np.int64)), (st["sums"], st["squares"], float(st["n"]))


class Layer(torch.nn.Module):
    def __init__(self, w, heads, dropout):
        super().__init__()
        self.heads = heads
        self.n1, self.n2 = torch.nn.LayerNorm(w), torch.nn.LayerNorm(w)
        self.att = torch.nn.MultiheadAttention(w, heads, dropout=dropout, batch_first=True)
        self.ff = torch.nn.Sequential(torch.nn.Linear(w, 4 * w), torch.nn.GELU(), torch.nn.Dropout(dropout), torch.nn.Linear(4 * w, w))
        self.drop = torch.nn.Dropout(dropout)
        self.scale = torch.nn.Parameter(torch.ones(heads))

    def forward(self, h, edge):
        bias = (edge[:, None] * self.scale[None, :, None, None]).flatten(0, 1)  # (B*heads, 75, 75)
        a = self.n1(h)
        h = h + self.drop(self.att(a, a, a, attn_mask=bias, need_weights=False)[0])
        return h + self.drop(self.ff(self.n2(h)))


class Net(torch.nn.Module):
    def __init__(self, dim, width, layers, mean, std, dropout, steps):
        super().__init__()
        self.steps = steps
        self.register_buffer("mean", torch.tensor(mean, dtype=torch.float32))
        self.register_buffer("std", torch.tensor(std, dtype=torch.float32))
        self.register_buffer("stock", STOCK.clone())
        self.inp = torch.nn.Linear(dim, width)
        self.slot = torch.nn.Embedding(SLOTS, width)
        self.layers = torch.nn.ModuleList([Layer(width, 8, dropout) for _ in range(layers)])
        self.norm = torch.nn.LayerNorm(width)
        self.head = torch.nn.Linear(width, RANKS)
        torch.nn.init.zeros_(self.head.weight)
        torch.nn.init.zeros_(self.head.bias)

    def forward(self, x, edge, p):
        h = self.inp((x - self.mean) / self.std) + self.slot.weight
        for layer in self.layers:
            h = layer(h, edge)
        shift = 4.0 * torch.tanh(self.head(self.norm(h)) / 4.0)
        if self.steps:
            q = project(p, shift, self.stock, self.steps)
            return torch.log(q.clamp_min(1e-12))
        logits = torch.log(p.clamp_min(1e-30)) + shift
        return torch.log_softmax(logits.masked_fill(p == 0, -1e9), -1)


def batches(d, idx, bs, dev):
    for i in range(0, len(idx), bs):
        j = np.sort(idx[i:i + bs])
        live = torch.from_numpy(d["live"][j])
        yield (torch.from_numpy(d["x"][j].astype(np.float32)).to(dev), torch.from_numpy(d["edge"][j].astype(np.float32)).to(dev),
               torch.from_numpy(d["p"][j]).to(dev), torch.from_numpy(d["y"][j]), live)


def pick(lp, y, live):
    """log-probability of the true rank on live slots (CPU gather: DML lacks some scatter/gather paths)."""
    oh = torch.nn.functional.one_hot(y.clamp_min(0), RANKS).float().to(lp.device)
    return (lp * oh).sum(-1), live.float().to(lp.device)


def nll(net, d, dev, bs=256):
    net.eval()
    tot = base = 0.0
    cnt = 0
    with torch.no_grad():
        for x, e, p, y, live in batches(d, np.arange(len(d["y"])), bs, dev):
            lp, lf = pick(net(x, e, p), y, live)
            tot -= float((lp * lf).sum())
            hv3, _ = pick(torch.log(p.clamp_min(1e-30)), y, live)  # base p on live rows = HV3 column
            base -= float((hv3 * lf).sum())
            cnt += int(live.sum())
    net.train()
    return tot / cnt, base / cnt, cnt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--layers", type=int, default=4)
    ap.add_argument("--width", type=int, default=256)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--bs", type=int, default=128)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--dropout", type=float, default=0.1)
    ap.add_argument("--wd", type=float, default=0.01)
    ap.add_argument("--project", type=int, default=12)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--seed", type=int, default=20261219)
    ap.add_argument("--library-only", action="store_true", help="extra league parts: keep only all-random-library games")
    ap.add_argument("--extra", nargs="*", default=[], help="extra train parts, e.g. lc1-a (league dump, B7 cache built by cache_lc1.py)")
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    np.random.seed(a.seed)
    torch.set_num_threads(4)
    if a.cpu:
        dev = torch.device("cpu")
    else:
        import torch_directml
        dev = torch_directml.device()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    parts, stats = zip(*[load(p, a.limit) for p in TRAIN] +
                       [load(p, a.limit, library_rows(p) if a.library_only else None) for p in a.extra])
    tr = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    del parts
    s1 = sum(s[0] for s in stats)
    s2 = sum(s[1] for s in stats)
    n = sum(s[2] for s in stats)
    mean = s1 / n
    std = np.sqrt(np.maximum(s2 / n - mean ** 2, 0)) + 1e-3
    # Selection on h5 (split 1, layout families disjoint from training, as B7's ladder). cal shares the training
    # split's layout families, so it rewards layout memorisation; it is logged only as a memorisation gauge.
    cal, _ = load("cal", a.limit)
    h5, _ = load("h5", a.limit)
    h6, _ = load("h6", a.limit)
    print(json.dumps(dict(stage="loaded", roots=len(tr["y"]), dim=int(tr["x"].shape[2]), seconds=round(time.time() - t0))), flush=True)
    net = Net(tr["x"].shape[2], a.width, a.layers, mean, std, a.dropout, a.project).to(dev)
    params = sum(p.numel() for p in net.parameters())
    opt = AdamW(net.parameters(), a.lr, wd=a.wd)
    steps = a.epochs * math.ceil(len(tr["y"]) / a.bs)
    step = 0
    best = (math.inf, None)
    log = []
    for ep in range(a.epochs):
        t1 = time.time()
        run = 0.0
        for x, e, p, y, live in batches(tr, np.random.permutation(len(tr["y"])), a.bs, dev):
            if not live.any():
                continue
            lr = a.lr * min(1.0, (step + 1) / 300) * 0.5 * (1 + math.cos(math.pi * step / steps))
            lp, lf = pick(net(x, e, p), y, live)
            loss = -(lp * lf).sum() / lf.sum()
            opt.zero_grad()
            loss.backward()
            opt.step(lr)
            step += 1
            if step % 100 == 0:
                run = float(loss)
        c, cb, _ = nll(net, cal, dev)
        v, vb, _ = nll(net, h5, dev)
        row = dict(epoch=ep + 1, train_last=round(run, 4), cal_gain=round(cb - c, 5), h5_gain=round(vb - v, 5),
                   seconds=round(time.time() - t1))
        log.append(row)
        print(json.dumps(row), flush=True)
        if v < best[0]:
            best = (v, {k: t.detach().cpu().clone() for k, t in net.state_dict().items()})
    net.load_state_dict(best[1])
    h, hb, cnt = nll(net, h6, dev)
    assert a.limit or cnt == 273691, cnt  # same piece set as train0 / B7 h6 (HV3 reference 1.6204)
    rep = dict(script="train1", seed=a.seed, extra=a.extra, library_only=a.library_only, project=a.project, dropout=a.dropout, wd=a.wd, layers=a.layers, width=a.width, params=params,
               epochs=a.epochs, lr=a.lr, bs=a.bs, limit=a.limit, train_roots=len(tr["y"]), best_h5=round(best[0], 5),
               h6=round(h, 5), h6_hv3=round(hb, 5), h6_gain_vs_hv3=round(hb - h, 5), b7_h6_gain_vs_hv3=0.05978,
               h6_gain_vs_b7=round(hb - h - 0.05978, 5), h6_pieces=cnt, log=log, minutes=round((time.time() - t0) / 60, 1))
    torch.save(best[1], out / "model.pt")
    (out / "report.json").write_text(json.dumps(rep, indent=1) + "\n")
    print(json.dumps({k: v for k, v in rep.items() if k != "log"}), flush=True)


if __name__ == "__main__":
    main()

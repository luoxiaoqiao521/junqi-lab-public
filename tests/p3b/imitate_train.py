"""P3B-0C imitation cold start: AtaraxosMoveNet (DeepJunqi Apache-2.0 structure, our random init) trained on DirectML to
predict HV11's move (policy cross-entropy) and the game outcome (loss/draw/win head) from tests/p3b/imitate_data.py shards.
Held-out games: game id % 20 == 0. Board features are computed on the CPU (tests/p3b/bench0b.py: DirectML lacks the
bitwise ops); the transformer runs on the GPU.

  imitate_train.py <out_dir> <shard.npz>... [--depth 6] [--width 256] [--epochs 3] [--lr 3e-4] [--batch 256]
Prints one JSON line per epoch and a final line; saves <out_dir>/model.pt (state_dict + config).
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, "D:/junqi-lab/tests/p3b")
import bench0b as B  # noqa: E402  (also applies the DirectML one_hot shim)

KEYS = ["cells", "history", "global", "piece_support", "capture_counts", "remaining_inventory"]


def load(paths):
    parts = [np.load(p) for p in paths]
    d = {k: np.concatenate([p[k] for p in parts]) for k in KEYS + ["label", "outcome", "game", "ply"]}
    legal, offsets = [], [0]
    for p in parts:
        legal.append(p["legal"])
        offsets.extend((p["offsets"][1:] + offsets[-1]).tolist())
    d["legal"] = np.concatenate(legal)
    d["offsets"] = np.asarray(offsets, np.int64)
    return d


def batch(d, idx, dev):
    cpu = {}
    for k in KEYS:
        x = d[k][idx]
        if x.dtype in (np.uint16, np.int16, np.int32):
            x = x.astype(np.int64)
        cpu[k] = torch.from_numpy(x)
    lens = d["offsets"][idx + 1] - d["offsets"][idx]
    legal = np.full((len(idx), int(lens.max())), -1, np.int64)
    for i, j in enumerate(idx):
        legal[i, :lens[i]] = d["legal"][d["offsets"][j]:d["offsets"][j + 1]]
    obs = {"_board": B.board_features(cpu).to(dev), "global": cpu["global"].float().to(dev),
           "capture_counts": torch.from_numpy(d["capture_counts"][idx]).to(dev), "history": cpu["history"]}
    return obs, torch.from_numpy(legal).to(dev), torch.from_numpy(d["label"][idx].astype(np.int64)), \
        torch.from_numpy(d["outcome"][idx].astype(np.int64))


def losses(net, obs, legal, label, outcome, dev):
    logits, out = net(obs, legal, return_outcome_logits=True)
    lp = torch.log_softmax(logits, -1).masked_fill(legal < 0, 0.0)
    pol = -(lp * torch.nn.functional.one_hot(label, legal.shape[1]).to(dev)).sum(-1)
    lo = torch.log_softmax(out, -1)
    val = -(lo * torch.nn.functional.one_hot(outcome, 3).to(dev)).sum(-1)
    top1 = (logits.argmax(-1).cpu() == label).float()
    return pol, val, top1


def evaluate(net, d, idx, dev, bs=512):
    net.eval()
    tp = tv = ta = 0.0
    with torch.no_grad():
        for i in range(0, len(idx), bs):
            obs, legal, label, outcome = batch(d, idx[i:i + bs], dev)
            p, v, a = losses(net, obs, legal, label, outcome, dev)
            tp += float(p.sum()); tv += float(v.sum()); ta += float(a.sum())
    net.train()
    n = len(idx)
    return tp / n, tv / n, ta / n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("shards", nargs="+")
    ap.add_argument("--depth", type=int, default=6)
    ap.add_argument("--width", type=int, default=256)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--value-weight", type=float, default=0.5)
    ap.add_argument("--seed", type=int, default=20261219)
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    rng = np.random.default_rng(a.seed)
    torch.set_num_threads(6)
    torch.backends.mha.set_fastpath_enabled(False)
    import torch_directml
    dev = torch_directml.device()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    d = load(a.shards)
    held = d["game"] % 20 == 0
    tr, va = np.flatnonzero(~held), np.flatnonzero(held)
    va = va[rng.permutation(len(va))[:20000]]
    cfg = dict(width=a.width, depth=a.depth, heads=8, history_length=B.H, use_capture_counts=True)
    net = B.AtaraxosMoveNet(**cfg)
    net.phase_scale = net.phase_scale.float()
    B.use_cpu_features(net)
    net = net.to(dev)
    opt = B.AdamW(net.parameters(), a.lr)
    steps = a.epochs * (len(tr) // a.batch)
    print(json.dumps(dict(stage="loaded", positions=len(d["label"]), train=len(tr), val=len(va),
                          games=int(len(np.unique(d["game"]))), seconds=round(time.time() - t0))), flush=True)
    step = 0
    log = []
    for ep in range(a.epochs):
        t1 = time.time()
        order = tr[rng.permutation(len(tr))]
        run = []
        for i in range(0, len(order) - a.batch + 1, a.batch):
            lr = a.lr * min(1.0, (step + 1) / 500) * 0.5 * (1 + math.cos(math.pi * step / steps))
            obs, legal, label, outcome = batch(d, order[i:i + a.batch], dev)
            p, v, _ = losses(net, obs, legal, label, outcome, dev)
            loss = p.mean() + a.value_weight * v.mean()
            opt.zero_grad()
            loss.backward()
            opt.step(lr)
            step += 1
            if step % 200 == 0:
                run.append(float(loss))
        vp, vv, acc = evaluate(net, d, va, dev)
        row = dict(epoch=ep + 1, train_loss=round(float(np.mean(run[-20:])) if run else -1, 4), val_policy_nll=round(vp, 4),
                   val_top1=round(acc, 4), val_outcome_nll=round(vv, 4), minutes=round((time.time() - t1) / 60, 1))
        log.append(row)
        print(json.dumps(row), flush=True)
        torch.save(dict(config=cfg, state={k: v.detach().cpu() for k, v in net.state_dict().items()}, log=log), out / "model.pt")
    print(json.dumps(dict(stage="done", out=str(out), minutes=round((time.time() - t0) / 60, 1), final=log[-1])), flush=True)


if __name__ == "__main__":
    main()

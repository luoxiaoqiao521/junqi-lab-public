"""Uniform checkpoint average ("model soup" / SWA) of DeepJunqi move_train snapshots.

usage: python tools/soup.py <out.pt> <ckpt.pt> [<ckpt.pt> ...]
Averages every floating tensor of 'model' and 'pass_policy' over the given snapshots (same architecture); all other
fields are copied from the last snapshot, so the output loads wherever a move_train snapshot does (eval_dj,
--warm-start). Records the sources under 'soup'.
"""
import sys

import torch


def main(out, paths):
    acc, last = None, None
    for p in paths:
        c = torch.load(p, map_location="cpu", weights_only=False)
        last = c
        parts = {k: c[k] for k in ("model", "pass_policy") if isinstance(c.get(k), dict)}
        if acc is None:
            acc = {k: {n: t.double().clone() if t.is_floating_point() else t.clone() for n, t in d.items()}
                   for k, d in parts.items()}
            continue
        for k, d in parts.items():
            for n, t in d.items():
                if t.is_floating_point():
                    acc[k][n] += t.double()
    for k, d in acc.items():
        last[k] = {n: (t / len(paths)).to(last[k][n].dtype) if t.is_floating_point() else t for n, t in d.items()}
    last["soup"] = [str(p) for p in paths]
    torch.save(last, out)
    print(f"{out}: average of {len(paths)} snapshots")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])

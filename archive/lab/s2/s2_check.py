"""S2 zero-game check: identity log-loss of hidden enemy pieces under HV1's belief rows vs b3-0 rows, on the same fresh
double-open positions (ol_dump rows; truth file is a label only). Game-bootstrap CI (5,000, seed 7). One JSON line.
Gate (pre-registered in build/queues/s2zero.json): b3-0 better by >= 0.02 nat with CI excluding 0 -> S2 screen.
Usage: s2_check.py <hv1_prefix> <b30_prefix>"""
import json
import sys
import numpy as np

NODES, F = 129, 24
POS = 8 + NODES * F + 17


def nll(prefix):
    p = np.fromfile(prefix + ".pos", "<f4").reshape(-1, POS)
    t = np.fromfile(prefix + ".truth", "<f4").reshape(-1, 1 + NODES)
    assert (p[:, 0] == t[:, 0]).all()
    rows = p[:, 8:8 + NODES * F].reshape(-1, NODES, F)[:, :, 4:16]
    lab = t[:, 1:].astype(int)
    m = lab >= 0
    prob = np.take_along_axis(rows, np.clip(lab, 0, 11)[..., None], 2)[..., 0]
    loss = -np.log(np.clip(prob, 1e-6, 1))
    return p[:, 1], p[:, 0], (loss * m).sum(1), m.sum(1)


def main():
    g1, id1, l1, n1 = nll(sys.argv[1])
    g2, id2, l2, n2 = nll(sys.argv[2])
    assert (id1 == id2).all() and (n1 == n2).all(), "the two dumps must hold the same positions"
    ug, inv = np.unique(g1, return_inverse=True)
    a, b, n = np.bincount(inv, l1), np.bincount(inv, l2), np.bincount(inv, n1)
    d = (b - a)
    rng = np.random.default_rng(7)
    boot = rng.integers(len(ug), size=(5000, len(ug)))
    ci = np.percentile(d[boot].sum(1) / n[boot].sum(1), [2.5, 97.5])
    diff = d.sum() / n.sum()
    out = dict(games=len(ug), positions=len(g1), hidden_pieces=int(n.sum()), hv1_nll=round(float(a.sum() / n.sum()), 4),
               b30_nll=round(float(b.sum() / n.sum()), 4), diff=round(float(diff), 4), ci=[round(float(x), 4) for x in ci])
    out["passes"] = bool(diff <= -0.02 and ci[1] < 0)
    print(json.dumps(out))


if __name__ == "__main__":
    main()

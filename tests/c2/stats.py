"""C2 match summary: pair score, SE, z, time and nodes per move (reuses tests/b7/fie/match_stats.py).
Usage: python tests/c2/stats.py <kind screen|confirm|anchor|timing> <games.jsonl>...  (files in wave order)
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tests/b7/fie'))
from match_stats import performance, score_units, LOOKS  # noqa: E402


def load(files):
    rows = []
    for f in files:
        rows += [json.loads(line) for line in Path(f).read_bytes().splitlines()]
    for i, r in enumerate(rows):
        assert r['units'] == score_units(r['result'], r['swap']) and r['swap'] == i % 2
        assert r['a'][0] + r['b'][0] == r['plies']
    return rows


def timing(rows):
    z = np.array([[*r['a'], *r['b']] for r in rows], dtype=float)  # moves, ms, nodes, fallbacks per side
    def ratio(a):
        return (a[..., 1] / a[..., 0]) / (a[..., 5] / a[..., 4])
    total = z.sum(0)
    leave = total - z.reshape(-1, 2, 8).sum(1)
    n = len(leave)
    se = float(ratio(leave).std(ddof=0) * math.sqrt(n - 1))
    return dict(a_ms=total[1] / total[0], b_ms=total[5] / total[4], a_nodes=total[2] / total[0],
                b_nodes=total[6] / total[4], ratio=float(ratio(total)), ratio_se=se,
                fallbacks_a=int(total[3]), fallbacks_b=int(total[7]))


def main(kind, files):
    rows = load(files)
    out = dict(kind=kind, timing=timing(rows))
    if kind != 'timing':
        v = performance(rows)
        out.update(v)
        if kind == 'screen':
            crit, lower = LOOKS[v['pairs']]
            out['verdict'] = ('SCREEN_CROSSED' if v['z'] >= crit else 'SCREEN_FUTILE' if lower is not None and v['score'] < lower
                              else 'SCREEN_FINAL' if lower is None else 'CONTINUE')
        elif kind == 'confirm':
            out['verdict'] = 'CONFIRM_PASS' if v['score'] >= .53 and v['z'] >= 1.644854 else 'CONFIRM_BELOW'
        else:
            out['verdict'] = 'ANCHOR_PASS' if v['score'] >= .542 - 2 * v['se'] else 'ANCHOR_FAIL'
    print(json.dumps(out, default=float))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:])

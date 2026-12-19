"""Paired score, SE, z and per-side timing for JB game rows (one JSON row per game).

usage: python tests/jb/stats.py <games.jsonl> [<games.jsonl> ...]
"""
import json
import math
import sys
from collections import defaultdict


def summary(paths):
    rows = [json.loads(s) for p in paths for s in open(p, encoding='utf-8') if s.strip()]
    pairs = defaultdict(list)
    for r in rows:
        pairs[(r['split'], r['pair'])].append(r)
    assert all(len(v) == 2 and {x['swap'] for x in v} == {0, 1} for v in pairs.values()), 'incomplete pair'
    scores = [sum(x['units'] for x in v) / 4 for v in pairs.values()]
    n = len(scores)
    mean = sum(scores) / n
    sd = math.sqrt(sum((s - mean) ** 2 for s in scores) / (n - 1))
    se = sd / math.sqrt(n)
    side = {k: [sum(r[k][i] for r in rows) for i in range(3)] for k in ('a', 'b')}
    ms = {k: side[k][1] / side[k][0] for k in side}
    nodes = {k: side[k][2] / side[k][0] for k in side}
    wdl = [sum(r['units'] == 2 for r in rows), sum(r['units'] == 1 for r in rows), sum(r['units'] == 0 for r in rows)]
    elo = -400 * math.log10(1 / mean - 1) if 0 < mean < 1 else float('nan')
    return dict(pairs=n, games=len(rows), score=round(mean, 5), se=round(se, 5), z=round((mean - .5) / se, 3),
                elo=round(elo, 1), wdl=wdl, jb=sorted({r['jb'] for r in rows}), opponent=sorted({r['opponent'] for r in rows}),
                a_ms=round(ms['a'], 2), b_ms=round(ms['b'], 2), ms_ratio=round(ms['a'] / ms['b'], 4),
                a_nodes=round(nodes['a'], 1), b_nodes=round(nodes['b'], 1), mean_plies=round(sum(r['plies'] for r in rows) / len(rows), 1))


if __name__ == '__main__':
    print(json.dumps(summary(sys.argv[1:])))

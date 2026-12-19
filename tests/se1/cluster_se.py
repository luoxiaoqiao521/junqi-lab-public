"""SE1: naive pair SE vs layout-clustered SE (delete-one-layout-row jackknife) for runs that log their chooser rows.
Aggregates only. usage: cluster_se.py <name>=<run.jsonl>[,<run.jsonl>...] ...
Pair score = (units of both seatings)/4. The jackknife drops, for each layout row r, every pair that uses r."""
import json
import math
import sys
from collections import defaultdict


def pairs(paths):
    rows = [json.loads(l) for p in paths for l in open(p) if l.startswith('{')]
    by = defaultdict(list)
    for r in rows:
        by[(r['split'], r['pair'])].append(r)
    out = []
    for k, v in by.items():
        assert len(v) == 2, k
        ids = set(v[0]['rows']) | set(v[1]['rows'])
        out.append((sum(x['units'] for x in v) / 4, ids))
    return out


def report(name, paths):
    ps = pairs(paths)
    n = len(ps)
    s = [x for x, _ in ps]
    mean = sum(s) / n
    naive = math.sqrt(sum((x - mean) ** 2 for x in s) / (n - 1) / n)
    layouts = sorted(set().union(*[ids for _, ids in ps]))
    est = []
    for r in layouts:
        keep = [x for x, ids in ps if r not in ids]
        est.append(sum(keep) / len(keep))
    g = len(est)
    m = sum(est) / g
    jk = math.sqrt((g - 1) / g * sum((e - m) ** 2 for e in est))
    # first-seat / deal effect is already inside the pair (both seatings share the deal); report layout clustering only
    print(json.dumps(dict(run=name, pairs=n, score=round(mean, 4), naive_se=round(naive, 4), layout_jackknife_se=round(jk, 4),
                          ratio=round(jk / naive, 2), layouts=g, z_naive=round((mean - .5) / naive, 2),
                          z_cluster=round((mean - .5) / jk, 2))))


if __name__ == '__main__':
    for arg in sys.argv[1:]:
        name, files = arg.split('=', 1)
        report(name, files.split(','))

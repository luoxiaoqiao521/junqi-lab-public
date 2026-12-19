"""N5 statistics. Per run: tests/c1/screen.py summary (pair score = units of both seatings / 4, SE over pairs,
W/D/L games, ms/move and nodes/move per side). With --slope <750.jsonl> <3000.jsonl>: doublings from measured
nodes/move, points per doubling (least squares through the origin) with SE.
usage: summary.py <rows.jsonl>...  |  summary.py --slope <a.jsonl> <b.jsonl>"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'c1'))
from screen import summary  # noqa: E402


def slope(paths):
    arms = []
    for p in paths:
        s = summary([p])
        x = math.log2(s['nodes_per_move'][0] / s['nodes_per_move'][1])
        y, se = 100 * (s['score'] - .5), 100 * s['se']
        arms.append(dict(run=Path(p).name, doublings=round(x, 3), points=round(y, 2), se=round(se, 2),
                         per_doubling=round(y / x, 2), per_doubling_se=round(se / abs(x), 2),
                         lo95_score=round(s['score'] - 1.96 * s['se'], 4)))
    sxx = sum(a['doublings'] ** 2 for a in arms)
    b = sum(a['doublings'] * a['points'] for a in arms) / sxx
    se = math.sqrt(sum(a['doublings'] ** 2 * a['se'] ** 2 for a in arms)) / sxx
    return dict(arms=arms, slope_points_per_doubling=round(b, 2), slope_se=round(se, 2),
                slope_lo95=round(b - 1.96 * se, 2), slope_hi95=round(b + 1.96 * se, 2))


if __name__ == '__main__':
    if sys.argv[1] == '--slope':
        print(json.dumps(slope(sys.argv[2:])))
    else:
        for p in sys.argv[1:]:
            print(Path(p).name, json.dumps(summary([p])))

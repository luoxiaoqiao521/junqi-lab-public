"""MX1 league summary (aggregates only): per pairing the first-drawn side's score +- SE, draw rate, plies; marshal
survival at ply 40 per player type; mix shares, layouts, exploration.

usage: python tests/ext/league_table.py <league stdout .jsonl>...
"""
import json
import math
import sys
from collections import defaultdict

MIX = ["holder", "bait", "base", "self", "current"]


def main(paths):
    games = [json.loads(line) for p in paths for line in open(p) if line.startswith('{"index"')]
    idx = [g["index"] for g in games]
    assert len(idx) == len(set(idx)), "duplicate game"
    pair = defaultdict(list)
    m40 = defaultdict(lambda: [0, 0])
    mix = defaultdict(int)
    for g in games:
        r = g["result"]
        s = 1.0 if r == 1 + g["team_a"] else 0.0 if r in (1, 2) else 0.5
        pair[(MIX[g["mix"]], g["a"], g["b"])].append((s, r >= 3, r == 4, g["plies"]))
        mix[MIX[g["mix"]]] += 1
        for seat in range(4):
            code = g["a"] if seat % 2 == g["team_a"] else g["b"]
            m40[code][0] += (g["m40"] >> seat) & 1
            m40[code][1] += 1
    print(json.dumps(dict(games=len(games), mix={k: mix[k] for k in MIX}, chooser=sum(g["mode"] for g in games),
                          explored_moves=sum(g["explored"] for g in games),
                          draws=sum(g["result"] == 3 for g in games), truncated=sum(g["result"] == 4 for g in games),
                          mean_plies=round(sum(g["plies"] for g in games) / len(games), 1))))
    for k in sorted(pair):
        v = pair[k]
        n = len(v)
        mean = sum(x[0] for x in v) / n
        sd = math.sqrt(sum((x[0] - mean) ** 2 for x in v) / (n - 1)) if n > 1 else 0.
        print(json.dumps(dict(mix=k[0], a=k[1], b=k[2], games=n, score_a=round(mean, 4), se=round(sd / math.sqrt(n), 4),
                              draw_rate=round(sum(x[1] for x in v) / n, 4), truncated=sum(x[2] for x in v),
                              plies=round(sum(x[3] for x in v) / n, 1))))
    for code in sorted(m40):
        a, n = m40[code]
        print(json.dumps(dict(player=code, seat_games=n, marshal_alive_ply40=round(a / n, 4),
                              se=round(math.sqrt(a / n * (1 - a / n) / n), 4))))


if __name__ == "__main__":
    main(sys.argv[1:])

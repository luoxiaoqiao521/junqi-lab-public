"""EXT1a yardstick table: per-opponent paired score +- SE (tests/c1/screen.py rules), mean over opponents and the worst one.

usage: python tests/ext/table.py <rows.jsonl>...   (one yard run per file; aggregates only)
"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "c1"))
from screen import summary  # noqa: E402


def main(paths):
    rows = []
    for p in paths:
        first = json.loads(open(p).readline())
        s = summary([p])
        act = [0, 0, 0]
        for line in open(p):
            r = json.loads(line)
            act[0] += r["a"][0]; act[1] += r["act_a"][0]; act[2] += r["act_a"][1]
        rows.append(dict(cand=first["cand"], opp=first["opp"], layouts=first["layouts"], pairs=s["pairs"],
                         score=s["score"], se=s["se"], time_ratio=s["time_ratio"], wdl=s["wins_draws_losses"],
                         cand_filter_or_bonus_live=round(act[1] / act[0], 4), cand_acted=round(act[2] / act[0], 4)))
    for lay in sorted({r["layouts"] for r in rows}):
        sub = [r for r in rows if r["layouts"] == lay]
        mean = sum(r["score"] for r in sub) / len(sub)
        se = math.sqrt(sum(r["se"] ** 2 for r in sub)) / len(sub)
        worst = min(sub, key=lambda r: r["score"])
        print(json.dumps(dict(layouts=lay, opponents=len(sub), mean=round(mean, 4), mean_se=round(se, 4),
                              worst=worst["opp"], worst_score=worst["score"], worst_se=worst["se"])))
    for r in rows:
        print(json.dumps(r))


if __name__ == "__main__":
    main(sys.argv[1:])

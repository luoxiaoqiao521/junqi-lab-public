"""B5-DO layout chooser: the B5-0 procedure (tests/b5/chooser.py) fitted ONLY on split-0 double-open self-play.

Fit data (pre-stated in tests/b5do/prereg.json): build/b5do/g3_deals.jsonl (HV1 double-open self-play, split 0,
3500-5499) pooled with build/b5do/j2_deals.jsonl (HV6 double-open self-play, split 0, 30000-39999 allocation).
Both players are symmetric self-play, so every game is a paired own-vs-opponent layout contrast; truncated games
(result 4) are dropped (P31). Candidates: split-0 R1-R4 library layouts seen in the fit data. Rules, repeated halves
(200), seed, top 10% and the selection rule (highest mean cross-fit gain; ties within 0.002 per seat to `combined`)
are those of B5-0, imported unchanged. Output: build/b5do/chosen.json and chosen.txt.
Referee-side offline table; no game is played and no split-1/2 data is read.
"""
import json
import math
import sys
from hashlib import sha256
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "an"))
from common import library, features  # noqa: E402
from p6 import classes  # noqa: E402
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location("b5_chooser", HERE.parent / "b5" / "chooser.py")
b5 = importlib.util.module_from_spec(_spec)  # B5-0 procedure: model_parts, scores, top_set, realised, REPS, RNG
_spec.loader.exec_module(b5)

OUT = Path("D:/junqi-lab/build/b5do")
SOURCES = {"g3": (3500, 5500), "j2": (30000, 40000)}


def deals():
    head, games = None, []
    for name, (lo, hi) in SOURCES.items():
        lines = (OUT / f"{name}_deals.jsonl").read_text().splitlines()
        h = json.loads(lines[0])
        assert head is None or (h["slots"] == head["slots"] and h["pools"] == head["pools"])
        head = h
        rows = [json.loads(x) for x in lines[1:]]
        assert all(r["split"] == 0 and lo <= r["g"] < hi for r in rows), name
        games += [dict(r, source=name) for r in rows]
    assert len({(g["source"], g["g"]) for g in games}) == len(games)
    return head, games


def load():
    head, games = deals()
    games = [g for g in games if g["result"] in (1, 2, 3)]
    idx = np.array([g["idx"] for g in games])
    first = np.array([g["first"] for g in games])
    res = np.array([g["result"] for g in games])
    y = np.where(res == 1, 1.0, np.where(res == 2, 0.0, 0.5))
    counts = {s: sum(g["source"] == s for g in games) for s in SOURCES}
    return head, idx, first, y, counts


def main():
    head, idx, first, y, counts = load()
    rows = library()
    f = features(rows, head)
    pool0 = np.array(head["pools"][0])
    assert np.isin(idx, pool0).all()
    cand = np.array([i for i in pool0 if f["R1_4"][i] and i in set(idx.ravel())])
    cl = classes(f)
    names, lay, X = b5.model_parts(cl, idx, first)
    n = len(y)
    rules = ["layout", "feature", "combined"]
    gains = {r: [] for r in rules}
    for _ in range(b5.REPS):
        half = b5.RNG.random(n) < .5
        a, bb = np.flatnonzero(half), np.flatnonzero(~half)
        for r in rules:
            sc, _ = b5.scores(r, lay, X[a], idx[a], y[a])
            gains[r].append(b5.realised(b5.top_set(sc, cand), idx[bb], first[bb], y[bb]))
    cross = {r: dict(per_seat=float(np.mean(g)), two_seat=2 * float(np.mean(g)),
                     two_seat_ci=[2 * float(np.quantile(g, .025)), 2 * float(np.quantile(g, .975))])
             for r, g in gains.items()}
    best = max(rules, key=lambda r: cross[r]["per_seat"])
    if cross["combined"]["per_seat"] >= cross[best]["per_seat"] - .002:
        best = "combined"
    sc, info = b5.scores(best, lay, X, idx, y)
    top = b5.top_set(sc, cand)
    keys = ["R1", "R2", "R3", "R4", "R5", "mines_by_flag", "marshal_row", "big_front2", "eng_front2",
            "flag_left", "bombs_front3"]

    def dist(sel):
        out = {}
        for k in keys:
            vals, cnt = np.unique(f[k][sel].astype(int), return_counts=True)
            out[k] = {str(int(a)): round(float(c) / len(sel), 4) for a, c in zip(vals, cnt)}
        return out
    text = "".join(f"{i}\n" for i in top)
    (OUT / "chosen.txt").write_text(text, newline="\n")
    four_dark = set(int(x) for x in Path("D:/junqi-lab/build/b5/chosen.txt").read_text().split())
    res = dict(rule=best, crossfit=cross, reps=b5.REPS, games=int(n), games_by_source=counts, pool0=int(len(pool0)),
               candidates=int(len(cand)), chosen=int(len(top)), indices=[int(i) for i in top],
               scores=[float(sc[i]) for i in top], overlap_with_b5_four_dark=int(len(four_dark & set(top.tolist()))),
               candidate_score_mean=float(sc[cand].mean()), chosen_score_mean=float(sc[top].mean()),
               fit={k: (v.tolist() if isinstance(v, np.ndarray) else float(v)) for k, v in info.items()},
               terms=names, chosen_txt_sha256=sha256(text.encode()).hexdigest(),
               features_chosen=dist(top), features_candidates=dist(cand), features_pool0=dist(pool0))
    (OUT / "chosen.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: res[k] for k in ("rule", "crossfit", "games", "games_by_source", "candidates", "chosen",
                                          "overlap_with_b5_four_dark", "chosen_txt_sha256")}, indent=1))
    print("chosen features", json.dumps(res["features_chosen"]))


if __name__ == "__main__":
    main()

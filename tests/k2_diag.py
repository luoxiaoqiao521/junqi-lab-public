"""K2 diagnosis of K1: per-rank one-vs-rest Brier, within-seat top-1 and cross-enemy big-piece pick. Aggregates only."""

from collections import defaultdict
from importlib import import_module
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests"), str(ROOT / "tests/verify")]

from b1_material_fit import RANKS
from chain_h_factors import engine_games, human_games, native_rows

B1 = import_module("b1-bomb-value")
PLIES = (40, 80, 120, 160)
PER_INDEX = 1 + 2*len(RANKS) + 9 + 3


def rows():
    games = list(human_games()) + list(engine_games(required=True))
    for start in range(0, len(games), 64):
        batch = games[start:start+64]
        for line, game in native_rows(batch, B1.PRIOR, "--seat-posterior-diag"):
            values = list(map(float, line.split()))[3:]
            if len(values) != 4*PER_INDEX:
                raise ValueError("unexpected diagnostic width")
            yield game, [values[i*PER_INDEX:(i+1)*PER_INDEX] for i in range(4)]


def main():
    # family -> group -> summed vector per ply index
    fam = defaultdict(lambda: defaultdict(lambda: [[0.0]*PER_INDEX for _ in PLIES]))
    for game, blocks in rows():
        for group in ("human",) if game.group == "human" else ("t1",):
            acc = fam[group][game.family]
            for i, block in enumerate(blocks):
                acc[i] = [a+b for a, b in zip(acc[i], block)]
    out = {}
    for group, families in fam.items():
        total = [[sum(f[i][k] for f in families.values()) for k in range(PER_INDEX)] for i in range(len(PLIES))]
        g = {}
        for i, ply in enumerate(PLIES):
            t = total[i]
            n = t[0]
            brier = {RANKS[r]: [round(t[1+2*r]/n, 5), round(t[2+2*r]/n, 5)] for r in range(len(RANKS))}
            top = {q: [int(t[1+2*len(RANKS)+3*j]), round(t[2+2*len(RANKS)+3*j]/max(1, t[1+2*len(RANKS)+3*j]), 4),
                       round(t[3+2*len(RANKS)+3*j]/max(1, t[1+2*len(RANKS)+3*j]), 4)]
                   for j, q in enumerate(("marshal", "corps", "bomb"))}
            b = t[-3:]
            g[ply] = dict(pieces=int(n), brier_independent_joint=brier, top1_n_ind_joint=top,
                          big_pick_n_ind_joint=[int(b[0]), round(b[1]/max(1, b[0]), 4), round(b[2]/max(1, b[0]), 4)],
                          brier_total=[round(sum(v[0] for v in brier.values()), 5), round(sum(v[1] for v in brier.values()), 5)])
        # family bootstrap of joint-minus-independent hit rates, all plies pooled
        keys = list(families)
        def diff(sample, hit_ind, hit_joint, count):
            n = sum(sum(families[k][i][count] for i in range(len(PLIES))) for k in sample)
            a = sum(sum(families[k][i][hit_ind] for i in range(len(PLIES))) for k in sample)
            c = sum(sum(families[k][i][hit_joint] for i in range(len(PLIES))) for k in sample)
            return (c-a)/max(1, n)
        rng = Random(20261207)
        base = 1+2*len(RANKS)
        stats = {}
        for name, (cnt, hi, hj) in {"marshal_top1": (base, base+1, base+2), "corps_top1": (base+3, base+4, base+5),
                                    "bomb_top1": (base+6, base+7, base+8),
                                    "big_pick": (PER_INDEX-3, PER_INDEX-2, PER_INDEX-1)}.items():
            point = diff(keys, hi, hj, cnt)
            boot = sorted(diff([rng.choice(keys) for _ in keys], hi, hj, cnt) for _ in range(2000))
            stats[name] = [round(100*point, 2), round(100*boot[50], 2), round(100*boot[1949], 2)]
        out[group] = dict(by_ply=g, joint_minus_independent_pp_ci95=stats, families=len(keys))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

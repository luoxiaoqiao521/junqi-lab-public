"""Tactic table: how often, and with what result, tactics occur in human games and in a model's own games.

usage (PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build, TORCH_BLAS_PREFER_HIPBLASLT=0):
  tactics.py human                              human games (all splits; statistics only)
  tactics.py model <checkpoint> <name> [--games 256] [--seed 92000]   greedy self-play on held-out human layouts
  tactics.py show
Writes data/derived/human-dj/tactics.json, which tools/datapanel.py displays. These numbers describe play; they are
never a reward, a filter or a promotion criterion (approved TACTICS-no-bonus). Similar frequency is not equal quality.
"""
import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from junqi import CELLS, PASS_ACTION, SEATS, judge, transform_action

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / "data/derived/human-dj/tactics.json"
# name, numerator, denominator, label shown in the panel
METRICS = [("engineer_mines", "mine_eng", "mine_hit", "撞雷的子里工兵占比"),
           ("flag_after_clear", "flag_mine", "flag", "夺旗前40手内排过雷"),
           ("flag_two_pieces", "flag_multi", "flag", "夺旗时两枚以上己方子参战"),
           ("flag_partner", "flag_partner", "flag", "夺旗前搭档出过手"),
           ("punish_big", "bait_ok", "bait_open", "敌大子吃我小子后4手内被反杀"),
           ("bomb_top", "bomb_top", "bomb", "炸弹换到师长以上"),
           ("bomb_active", "bomb_att", "bomb", "炸弹主动出击占比"),
           ("attack_lost", "att_lose", "att", "进攻白送子占比"),
           ("big_lost", "big_die", "big_att", "大子进攻阵亡率"),
           ("clear_to_flag", "clear_flag", "clear", "排雷后40手内夺到该家旗")]


def result(a, d):
    if a == 10 or d == 10:
        return 0, 0
    if d == 11:
        return 1, 0
    if d == 9:
        return (1, 0) if a == 0 else (0, 1)
    return (0, 0) if a == d else ((1, 0) if a > d else (0, 1))


def events(layouts, first, direction, actions, seats=None, canonical=False):
    """Enemy collisions: (ply, mover, attacker kind, defender seat, defender kind, home seat of the cell, piece id, cell)."""
    g = judge.game_from_layouts(layouts, first=first, allow_pass=True, direction=direction)
    b = judge.snapshot(g)["board"].copy()
    home = b[:, 0].copy()
    uid = np.arange(CELLS)
    out = []
    for ply, a in enumerate(actions):
        a, m = int(a), int(g.turn)
        if a < PASS_ACTION:
            y = int(transform_action(a, m)) if canonical else a
            s, d = y // CELLS, y % CELLS
            if b[d, 0] >= 0:
                out.append((ply, m, int(b[s, 1]), int(b[d, 0]), int(b[d, 1]), int(home[d]), int(uid[s]), d))
            uid[d] = uid[s] if b[d, 0] < 0 or result(int(b[s, 1]), int(b[d, 1]))[0] else uid[d]
        g.step(a, canonical=canonical)
        b = judge.snapshot(g)["board"].copy()
    return out


def describe(E):
    c = defaultdict(float)
    for i, (p, m, a, ds, d, h, u, cell) in enumerate(E):
        sa, sd = result(a, d)
        c["att"] += 1
        c["att_lose"] += not sa and bool(sd)
        if 6 <= a <= 8:
            c["big_att"] += 1
            c["big_die"] += not sa
        if d == 9:
            c["mine_hit"] += 1
            c["mine_eng"] += a == 0
        if a == 10 or d == 10:
            c["bomb"] += 1
            c["bomb_att"] += a == 10
            c["bomb_top"] += 6 <= (d if a == 10 else a) <= 8
        after = E[i + 1:]
        if d == 11:
            prev = [e for e in E[:i] if p - e[0] <= 40 and e[1] % 2 == m % 2 and e[5] == ds and e[3] == ds]
            c["flag"] += 1
            c["flag_mine"] += any(e[4] == 9 and e[2] == 0 for e in prev)
            c["flag_multi"] += len({(e[1], e[6]) for e in prev} | {(m, u)}) >= 2
            c["flag_partner"] += any(e[1] != m for e in prev)
        if a == 0 and d == 9:
            c["clear"] += 1
            c["clear_flag"] += any(e[4] == 11 and e[3] == ds and e[1] % 2 == m % 2 and e[0] - p <= 40 for e in after)
        if 6 <= a <= 8 and d <= 3 and sa:
            c["bait_open"] += 1
            for e in after:
                if e[0] - p > 4:
                    break
                if e[7] == cell and e[3] == m and e[4] == a and e[1] % 2 == ds % 2:
                    c["bait_ok"] += not result(e[2], a)[1]
                    break
    return c


def table_row(games):
    out = {}
    boot = np.random.default_rng(0).integers(len(games), size=(300, len(games)))
    for name, num, den, _ in METRICS:
        x, y = (np.array([g[k] for g in games]) for k in (num, den))
        out[name] = [round(float(x.sum() / max(y.sum(), 1)), 4),
                     round(float((x[boot].sum(1) / np.maximum(y[boot].sum(1), 1)).std()), 4)]
    return out


def save(name, games, **info):
    t = json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}
    t[name] = dict(info, games=len(games), measured=time.strftime("%Y-%m-%d"), values=table_row(games))
    TABLE.write_text(json.dumps(t, indent=1, ensure_ascii=False), encoding="utf-8")
    print(name, json.dumps(t[name], ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("human", "model", "show"))
    ap.add_argument("checkpoint", nargs="?")
    ap.add_argument("name", nargs="?")
    ap.add_argument("--games", type=int, default=256)
    ap.add_argument("--seed", type=int, default=92000)
    a = ap.parse_args()
    if a.mode == "human":
        import human_games
        save("human", [describe(events(h["layouts"], h["first"], -1, h["actions"])) for h in human_games.load()], layouts="recorded")
    elif a.mode == "model":
        from junqi.agent import CheckpointPolicy
        from plan_search import selfplay
        pool = np.asarray(json.load(open(ROOT / "data/derived/layouts-dj/human-eval.json"))["layouts"], np.uint8)
        L = [pool[np.random.default_rng(a.seed + j).choice(len(pool), 4, replace=False)] for j in range(a.games)]
        F = [j % SEATS for j in range(a.games)]
        moves = selfplay(CheckpointPolicy(a.checkpoint, "cuda", True, temperature=0.0, precision="bf16"), L, F)
        save(a.name, [describe(events(x, f, 1, y, canonical=True)) for x, f, y in zip(L, F, moves)],
             layouts="human-eval", checkpoint=a.checkpoint)
    t = json.loads(TABLE.read_text(encoding="utf-8"))
    for name, _, _, label in METRICS:
        print(f"{label:<20}", *[f"{k} {100 * v['values'][name][0]:.0f}%±{100 * v['values'][name][1]:.0f}" for k, v in t.items()])


if __name__ == "__main__":
    main()

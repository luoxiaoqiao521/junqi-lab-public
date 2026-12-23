"""Decision-level comparison: what the human played vs what the model wants on the same position, and which one wins more.

usage: human_vs_model.py <checkpoint> --games 200 [--split eval|train] [--per-class 200] [--seed 1] [--out FILE.json]
(PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build, TORCH_BLAS_PREFER_HIPBLASLT=0)
1. Replays human games (tests/p3b/human_games.py); at every board move the model gives its first choice from the mover's
   own view. Moves are sorted into classes by PUBLIC facts plus the mover's own piece kinds.
   rate(class | available) is compared between human and model.
2. Where the two differ, both moves are forced on the true position and the model plays all four seats greedily to the
   end (truth only runs the judge; diagnostic, never a training label by itself). Paired score human - model, win/loss
   scale [-1, 1]; SE clustered by game. The continuation is the model's own play, so it favours the model's move:
   a positive number is conservative evidence for the human move.
"""
import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from junqi import CELLS, NO_ACTION, PASS_ACTION, RESIGN_ACTION, SEATS, judge, transform_action
from junqi.agent import CheckpointPolicy, four_dark_batch_policy_inputs, pad_legal, select_rows

sys.path.insert(0, str(Path(__file__).resolve().parent))
import human_games  # noqa: E402

CLASSES = ("bomb_recapture", "recapture", "bomb_other", "engineer_back", "big_attack", "mid_attack", "small_attack", "quiet")


def decide(pol, batch, direction):
    """Greedy choice for every running game: (active, chosen canonical ids, value for the mover)."""
    obs = batch.observe(history_limit=pol.history_length, canonical=True)
    active = np.flatnonzero(obs["global"][:, 4] == 0)
    if not active.size:
        return active, None, None
    ids, off = batch.legal_actions(canonical=True)
    rows, rid, roff = select_rows(obs, ids, off, active)
    mrows, mids = four_dark_batch_policy_inputs(rows, rid, direction)
    _, logits, value = pol.predict(mrows, mids, roff)
    pad = pad_legal(rid, roff)
    return active, pad[np.arange(len(active)), logits.argmax(1)], value


def classify(board, moved, killer, ply, s, d):
    if board[d, 0] < 0:
        return "quiet"
    k = board[s, 1]
    recap = d in killer and ply - killer[d] <= 4
    if k == 10:
        return "bomb_recapture" if recap else "bomb_other"
    if recap:
        return "recapture"
    if k == 0:
        return "engineer_back" if d < 120 and (d % 30) // 5 >= 4 and not moved[d] else "small_attack"
    return "big_attack" if k >= 6 else "mid_attack" if k >= 4 else "small_attack"


def playout(pol, games, direction, team, limit=5000):
    """Model plays all seats to the end; returns the result for `team` (+1 / 0 / -1). An unfinished game is an error, not a draw."""
    b = judge.batch_from_games(games)
    n = len(games)
    for _ in range(limit):
        act, a, v = decide(pol, b, direction)
        if not act.size:
            break
        x = np.full(n, NO_ACTION, np.int32)
        x[act] = a
        b.step(x, canonical=True)
    g = b.observe(history_limit=0)["global"]
    if (g[:, 4] == 0).any():
        raise RuntimeError("unfinished game")
    return np.where(g[:, 5] < 0, 0.0, np.where(g[:, 5] == team, 1.0, -1.0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint")
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--split", default="eval")
    ap.add_argument("--per-class", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--batch", type=int, default=512)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    t0 = time.time()
    rng = np.random.default_rng(a.seed)
    pol = CheckpointPolicy(a.checkpoint, "cuda", True, temperature=0.0, precision="bf16")
    H = human_games.load(a.split)
    H = [H[i] for i in rng.permutation(len(H))[:a.games]]
    new = lambda h: judge.game_from_layouts(h["layouts"], first=h["first"], direction=-1, allow_pass=True)
    G = [new(h) for h in H]
    n = len(H)
    batch = judge.batch_from_games(G)
    killer = [dict() for _ in H]
    have, hum, mod, both = (defaultdict(lambda: np.zeros(n)) for _ in range(4))
    pool, control = defaultdict(list), []
    sign = 1  # absolute = transform_action(canonical, seat); utils/build_positions.py uses the inverse. Checked every 50 plies.
    for ply in range(max(len(h["actions"]) for h in H)):
        live = [i for i in range(n) if ply < len(H[i]["actions"]) and not G[i].done]
        if not live:
            break
        act, choice, _ = decide(pol, batch, -1)
        want = dict(zip(act.tolist(), choice.tolist()))
        x = np.full(n, NO_ACTION, np.int32)
        for i in live:
            g, y = G[i], int(H[i]["actions"][ply])
            x[i] = y
            if y < PASS_ACTION and i in want and want[i] != PASS_ACTION:
                snap = judge.snapshot(g)
                b, mv, k = snap["board"], [z == "1" for z in reversed(snap["moved"])], killer[i]
                m = int(transform_action(int(want[i]), sign * int(g.turn)))
                cl = lambda z: classify(b, mv, k, ply, z // CELLS, z % CELLS)
                legal = [int(z) for z in g.legal_actions(canonical=False) if z < PASS_ACTION]
                if ply % 50 == 0 and m not in legal:
                    raise RuntimeError('model move is illegal after rotation')
                avail = {cl(z) for z in legal if b[z % CELLS, 0] >= 0} | {"quiet"}
                ch, cm = cl(y), cl(m)
                for q in avail:
                    have[q][i] += 1
                    hum[q][i] += ch == q
                    mod[q][i] += cm == q
                both["same_move"][i] += y == m
                both["n"][i] += 1
                if rng.random() < 0.01:  # positive control: a random legal move must lose to the model's move
                    control.append((i, ply, int(rng.choice(legal)), m))
                if y != m and ch != cm:
                    pool[(ch, cm)].append((i, ply, y, m))
                s, d = y // CELLS, y % CELLS
                hit = b[d, 0] >= 0
                k.pop(d, None)
                was = k.pop(s, None)
            else:
                s = d = None
            g.step(y)
            if s is not None:
                aft = judge.snapshot(g)["board"]
                if aft[d, 0] == b[s, 0] and aft[d, 1] == b[s, 1]:
                    if hit:
                        k[d] = ply
                    elif was is not None:
                        k[d] = was
        closed = False
        for i in live:  # a record that stops before the judge's end is closed by resignations, only to retire the slot
            if ply + 1 == len(H[i]["actions"]) and not G[i].done:
                for seat in range(SEATS):
                    if not G[i].done and judge.snapshot(G[i])["alive"][seat]:
                        G[i].step(RESIGN_ACTION + seat)
                closed = True
        if closed or any(int(x[i]) > PASS_ACTION for i in live):  # the batch judge has no resignation: copy the games
            batch = judge.batch_from_games(G)
        else:
            batch.step(x)
    boot = np.random.default_rng(0).integers(n, size=(400, n))

    def rate(u, v):
        r = u.sum() / max(v.sum(), 1)
        return round(float(r), 4), round(float((u[boot].sum(1) / np.maximum(v[boot].sum(1), 1)).std()), 4)
    rep = dict(checkpoint=a.checkpoint, games=n, decisions=int(both["n"].sum()), same_move=rate(both["same_move"], both["n"]),
               rates={q: dict(chances=int(have[q].sum()), human=rate(hum[q], have[q]), model=rate(mod[q], have[q])) for q in CLASSES},
               seconds_replay=round(time.time() - t0))
    print(json.dumps(rep, indent=1), flush=True)
    # paired playouts, grouped by the class the human chose instead of the model's, and the reverse
    jobs, tag = [], []
    for side in (0, 1):
        for q in CLASSES[:-1]:
            items = [z for key, v in pool.items() if key[side] == q for z in v]
            if len(items) < 30:
                continue
            for j in rng.permutation(len(items))[:a.per_class]:
                jobs.append(items[j]); tag.append((("human_did", "model_wanted")[side], q))
    for j in rng.permutation(len(control))[:a.per_class]:
        jobs.append(control[j]); tag.append(("control", "random_move"))
    res = np.zeros((len(jobs), 2))
    order = np.argsort([z[1] for z in jobs])
    for lo in range(0, len(jobs), a.batch):
        idx = order[lo:lo + a.batch]
        for arm in (0, 1):
            games, team = [], []
            for j in idx:
                i, ply, *mv = jobs[j]
                g = new(H[i])
                for z in H[i]["actions"][:ply]:
                    g.step(int(z))
                team.append(int(g.turn) % 2)
                g.step(mv[arm])
                games.append(g)
            res[idx, arm] = playout(pol, games, -1, np.asarray(team))
    out = {}
    for t in dict.fromkeys(tag):
        r = [j for j, z in enumerate(tag) if z == t]
        diff = defaultdict(list)
        for j in r:
            diff[jobs[j][0]].append(res[j, 0] - res[j, 1])
        v = np.array([[sum(z), len(z)] for z in diff.values()], float)
        bi = np.random.default_rng(0).integers(len(v), size=(1000, len(v)))
        out["/".join(t)] = dict(n=len(r), human_minus_model=round(v[:, 0].sum() / v[:, 1].sum(), 3),
                                se=round(float((v[bi, 0].sum(1) / v[bi, 1].sum(1)).std()), 3),
                                human_better=int(np.sum(res[r, 0] > res[r, 1])), model_better=int(np.sum(res[r, 0] < res[r, 1])))
    rep.update(playouts=out, seconds=round(time.time() - t0))
    print(json.dumps(out, indent=1), "seconds", rep["seconds"])
    if a.out:
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

"""Main line (approved MAINLINE-guess-search): guess the hidden pieces, keep adjusting to what the others do, let search use the guesses.

Finish tests: tests/p3b/mainline_check.py. Nothing here scores a tactic; only win value decides.
Intent (user, 2026-12-18): "strong players always hold a hypothesis and read the purpose behind the moves". For each other seat a pool of
complete candidate layouts comes from a base sampler. Each layout is replayed from the start, and at every past decision of that seat the
policy network, looking through that seat's own eyes, says how likely the move really played was. Layouts under which the moves make sense
gain weight: weight ~ exp(beta * sum of log-likelihood ratios), beta < 1 because the network is only a rough model of the player. Seats are
weighted separately and recombined, so the pool does not collapse onto one lucky whole board. Quiet moves count like any other move: leaving
a piece where it stands while moving something else is evidence too.

usage: mainline.py fit [--positions 60] [--boards 48] [--source human|selfplay]     chooses beta on half of the games, scores the rest
  human     held-out human games; the base library must not hold their layouts (factory_human_games)
  selfplay  positive control: the other seats ARE the policy network, so reading their moves must help clearly
"""
import argparse
import importlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
import numpy as np  # noqa: E402

NET = "D:/junqi-lab/build/djtrain/djh1/checkpoint_0014.pt"


def network(path=NET):
    from junqi.agent import CheckpointPolicy
    return CheckpointPolicy(path, "cuda", True, temperature=0.0, precision="bf16")


def make(spec):
    module, factory = spec.split(":")
    return getattr(importlib.import_module(module), factory)()


def layouts_of(games):
    from junqi import judge
    return np.stack([np.asarray(judge.record(g)["layouts"], np.uint8) for g in games])


def move_likelihood(policy, layouts, state, since=0, batch=1024):
    """log P(move played | layout) under the policy for every past move of the other three seats.
    layouts [W, 4, 25]; returns (plies [M], seats [M], logp [W, M]). The mover sees only its own pieces, so column m depends on the layout of
    seat seats[m] alone (and on public events)."""
    from junqi import PASS_ACTION, SEATS, judge, transform_action
    from junqi.agent import pad_legal, select_rows
    acts = np.asarray(state.actions, np.int64)
    W = len(layouts)
    b = judge.batch_from_games([judge.game_from_layouts(x, first=int(state.first), direction=1, allow_pass=True) for x in layouts])
    plies, seats, out = [], [], []
    for ply, a in enumerate(acts):
        g = b.observe(history_limit=0)["global"]
        seat = int((state.first - g[0, 11]) % SEATS)
        can = int(transform_action(int(a), -seat % SEATS)) if a < PASS_ACTION else int(a)
        if seat != state.seat and ply >= since and a <= PASS_ACTION:
            obs = b.observe(history_limit=policy.history_length, canonical=True)
            ids, off = b.legal_actions(canonical=True)
            rows, rid, roff = select_rows(obs, ids, off, np.arange(W))
            _, logits, _ = policy.predict(rows, rid, roff)
            pad = pad_legal(rid, roff)
            x = np.where(pad >= 0, np.asarray(logits, np.float64), -np.inf)
            x -= x.max(1, keepdims=True)
            lp = np.log(np.exp(x).sum(1))
            hit = np.where(pad == can, x, -np.inf).max(1) - lp
            plies.append(ply); seats.append(seat); out.append(hit)
        b.step(np.full(W, a, np.int32))
    return np.array(plies, int), np.array(seats, int), np.array(out).T.reshape(W, len(plies))


def weights(seats, logp, seat, beta, floor=-7.0):
    """Weight of every candidate layout of one seat. floor: a single odd move must not rule a layout out (players err; so does the model)."""
    use = seats == seat
    s = np.maximum(logp[:, use], floor).sum(1) * beta if use.any() else np.zeros(len(logp))
    w = np.exp(s - s.max())
    return w / w.sum()


def fit(a):
    import human_games
    from junqi import judge
    from junqi.search import build_constraints, information_state
    from mainline_check import clockwise
    pol, base, t0 = network(), make(a.base), time.time()
    if a.source == "selfplay":
        from plan_search import selfplay
        pool = np.asarray(json.load(open("D:/junqi-lab/data/derived/layouts-dj/human-eval-clean.json", encoding="utf-8"))["layouts"], np.uint8)
        L = [pool[np.random.default_rng(102000 + j).choice(len(pool), 4, replace=False)] for j in range(3 * a.positions)]
        H = [dict(layouts=x, first=j % 4, actions=y) for j, (x, y) in enumerate(zip(L, selfplay(pol, L, [j % 4 for j in range(len(L))])))]
        ready = lambda h: h
    else:
        H, ready = human_games.load("eval"), clockwise
    rows = []
    spans, betas = (24, 60, 10 ** 6), (0.0, 0.05, 0.1, 0.2, 0.35, 0.6, 1.0)
    for i in np.random.default_rng(11).permutation(len(H)):
        if len(rows) >= a.positions or time.time() - t0 > 60 * a.minutes:
            break
        h = ready(H[i])
        if len(h["actions"]) < 60:
            continue
        rng = np.random.default_rng([int(i), 1])
        stop = int(rng.integers(40, min(len(h["actions"]) - 1, 220)))
        g = judge.game_from_layouts(h["layouts"], first=h["first"], direction=1, allow_pass=True)
        for x in h["actions"][:stop]:
            g.step(int(x), canonical=True)
        if g.done:
            continue
        state = information_state(g, 256)
        games = base(state, a.boards, rng).games
        if len(games) < a.boards // 2:
            continue
        L, truth = layouts_of(games), np.asarray(h["layouts"]).reshape(-1)
        c = build_constraints(state)
        plies, seats, logp = move_likelihood(pol, L, state)
        rec = dict(game=int(i), ply=stop, bits={}, right={}, ess={})
        for span in spans:
            for beta in betas:
                bits, right, ess = [], [], []
                for e in ((state.seat + 1) % 4, (state.seat + 3) % 4):
                    piece = [int(p) for p in c.piece_at if p >= 0 and p // 25 == e and int(c.domains[p]) & (int(c.domains[p]) - 1)]
                    if not piece:
                        continue
                    keep = plies >= stop - span
                    w = weights(seats[keep], logp[:, keep], e, beta)
                    K = L.reshape(len(L), -1)[:, piece]
                    p = np.stack([(w[:, None] * (K == k)).sum(0) for k in range(12)], 1)
                    can = np.array([[int(c.domains[q]) >> k & 1 for k in range(12)] for q in piece], float)
                    p = 0.9 * p + 0.1 * can / can.sum(1, keepdims=True)
                    bits += (-np.log2(p[np.arange(len(piece)), truth[piece]])).tolist()
                    right += (p.argmax(1) == truth[piece]).tolist()
                    ess.append(1 / (w ** 2).sum() / len(w))
                key = f"{span if span < 10 ** 6 else 'all'}/{beta}"
                rec["bits"][key], rec["right"][key], rec["ess"][key] = [sum(bits), len(bits)], sum(right), float(np.mean(ess)) if ess else 1.0
        rows.append(rec)
        if len(rows) % 10 == 0:
            print(len(rows), "positions", round(time.time() - t0), "s", flush=True)
    A, B = [r for r in rows if r["game"] % 2 == 0], [r for r in rows if r["game"] % 2]

    def score(R, k):
        x = np.array([r["bits"][k] for r in R], float)
        return x[:, 0].sum() / x[:, 1].sum()
    keys = list(rows[0]["bits"])
    print("bits per open enemy piece by past plies used / beta (all positions):")
    for span in ("24", "60", "all"):
        print("  ", span, {k.split("/")[1]: float(round(score(rows, k), 3)) for k in keys if k.startswith(span + "/")},
              "share of layouts still alive", {k.split("/")[1]: round(float(np.mean([r["ess"][k] for r in rows])), 2) for k in keys if k.startswith(span + "/")})
    res = []
    for fit_, test in ((A, B), (B, A)):  # chosen on one half, scored on the other, both ways
        k = min(keys, key=lambda k: score(fit_, k))
        res.append((k, [(r["bits"][k][0] - r["bits"]["all/0.0"][0], r["bits"][k][1], r["right"][k] - r["right"]["all/0.0"]) for r in test]))
    d = np.array(res[0][1] + res[1][1], float)
    boot = np.random.default_rng(0).integers(len(d), size=(2000, len(d)))
    z = d[boot].sum(1)
    out = dict(source=a.source, base=a.base, positions=len(rows), pieces=int(d[:, 1].sum()), chosen=[k for k, _ in res], bits_before=round(score(rows, "all/0.0"), 3),
               change_in_bits=round(d[:, 0].sum() / d[:, 1].sum(), 4), se=round(float((z[:, 0] / z[:, 1]).std()), 4),
               change_in_exact_right=round(d[:, 2].sum() / d[:, 1].sum(), 4), seconds=round(time.time() - t0))
    print(json.dumps(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("fit",))
    ap.add_argument("--positions", type=int, default=60)
    ap.add_argument("--boards", type=int, default=48)
    ap.add_argument("--base")
    ap.add_argument("--source", choices=("human", "selfplay"), default="human")
    ap.add_argument("--minutes", type=float, default=8)
    args = ap.parse_args()
    args.base = args.base or ("guess_sampler:factory_human_games" if args.source == "human" else "guess_sampler:factory")
    fit(args)

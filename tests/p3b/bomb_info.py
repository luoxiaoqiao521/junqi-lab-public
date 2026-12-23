"""Offline information audit: how many bits about enemy bomb locations does belief v4 extract beyond the
rule-consistent prior, by game phase, moved status and distance to our top pieces? No games against other arms are
played, so it is cheap and needs no Elo noise budget. Diagnostic only (truth used as a label).

For every sampled decision point of HV14-greedy self-play and every enemy piece whose bomb status is unresolved in
the mover's piece_support:
  q   = rule-consistent prior  (bomb frequency over M worlds from junqi.search.sample_worlds; public info only)
  p   = belief v4 posterior    (bomb frequency over M worlds from BeliefSampler; public info only)
  y   = truth (judge)
  CE  in bits for q and for p (p smoothed toward q: (k + a*q) / (M + a), so a 0/M count is not infinite)
  IG  = CE_q - CE_p  (bits of bomb information v4 adds per unresolved piece), plus unbiased finite-M Brier for p
Reports means with game-clustered bootstrap 95% CIs, overall and by ply bucket, moved status and board distance to
the mover's marshal/general.

Reading it: IG near 0 where the oracle gain lives (early, near top pieces) means v4 extracts little there. Whether
that is irreducible needs the next step (the HV14 implicit-belief probe and a swap-invariance lower bound,
see the review note); this script gives the v4 line of the waterfall prior -> HV14 -> v4 -> H* -> truth.

usage: bomb_info.py <hv14.pt> <games> <seed0> [--worlds 64] [--per-game 6] [--device cuda] [--out rows.jsonl]
"""
import argparse
import json
import math
from collections import defaultdict, deque

import numpy as np

import junqi_four_dark as jf
from junqi import judge
from junqi.agent import four_dark_policy_inputs, make_policy

BOMB, MARSHAL, GENERAL = 10, 8, 7
BIT = 1 << BOMB
BUCKETS = [(0, 19), (20, 39), (40, 59), (60, 99), (100, 255), (256, 10 ** 9)]


def _distances():
    b = jf.board()
    adj = defaultdict(set)
    for a, c in np.concatenate([np.asarray(b["road_edges"]), np.asarray(b["rail_edges"])]):
        adj[int(a)].add(int(c))
        adj[int(c)].add(int(a))
    n = len(np.asarray(b["terrain"]))
    dist = np.full((n, n), 99, np.int64)
    for s in range(n):
        dist[s, s], q = 0, deque([s])
        while q:
            u = q.popleft()
            for v in adj[u]:
                if dist[s, v] == 99:
                    dist[s, v] = dist[s, u] + 1
                    q.append(v)
    return dist


def _freq(worlds, n):
    f = np.zeros(n)
    for w in worlds:
        f += judge.snapshot(w)["board"][:, 1] == BOMB
    return f / max(len(worlds), 1), len(worlds)


def _ce(y, p):
    p = min(max(p, 1e-12), 1 - 1e-12)
    return -math.log2(p if y else 1 - p)


def collect(args):
    from junqi.search import BeliefSampler, information_state, sample_worlds
    pol = make_policy(args.model, args.device, greedy=True)
    sampler = BeliefSampler.load(args.belief, args.device)
    rng = np.random.default_rng(args.seed0)
    dist = _distances()
    rows = []
    sink = open(args.out, "a", encoding="utf-8") if args.out else None  # one flush per game: partial runs keep their rows
    for gi in range(args.games):
        seed = args.seed0 + gi
        n_before = len(rows)
        g = judge.game_from_layouts(judge.random_layouts(seed), first=seed % 4, allow_pass=True, direction=1)
        while not g.done:
            view, legal, steps = four_dark_policy_inputs(g, pol.history_length)
            obs = {k: np.asarray(v)[None] for k, v in view.items()}
            # sample decision points on the fly (one per chosen ply), before the move is made
            if rng.random() < args.per_game / 300.0:
                rows.extend(_rows(g, gi, sampler, sample_worlds, information_state, rng, dist, args.worlds))
            act = pol(obs, np.asarray(legal), np.array([0, len(legal)], np.int64), rng)
            g.step(int(steps[int(np.flatnonzero(np.asarray(legal) == act[0])[0])]), canonical=True)
        if sink:
            for r in rows[n_before:]:
                sink.write(json.dumps(dict(r, seed=seed)) + "\n")
            sink.flush()
    return rows


def _rows(g, gi, sampler, sample_worlds, information_state, rng, dist, m):
    mover = int(g.turn)
    snap = judge.snapshot(g)
    owners, kinds, moved = snap["board"][:, 0], snap["board"][:, 1], snap["moved"][::-1]  # bitset text: last square first
    support = np.asarray(judge.observe_for(g, mover, history_limit=1, canonical=False)["piece_support"]).astype(np.int64)
    enemies = ((mover + 1) % 4, (mover + 3) % 4)
    cells = [int(c) for c in np.flatnonzero(np.isin(owners, enemies)) if support[c] & BIT and support[c] & ~BIT]
    if not cells:
        return []
    state = information_state(g, 256)
    q, mq = _freq(sample_worlds(state, m, rng).games, len(owners))
    p, mp = _freq(sampler(state, m, rng).games, len(owners))
    if mq < 2 or mp < 2:
        return []
    tops = [int(c) for c in np.flatnonzero((owners == mover) & np.isin(kinds, (MARSHAL, GENERAL)))]
    out = []
    for c in cells:
        y = int(kinds[c] == BOMB)
        qc = min(max(q[c], 0.5 / mq), 1 - 0.5 / mq)  # rule prior, kept off 0/1
        ps = (p[c] * mp + qc) / (mp + 1)  # prior-anchored smoothing, a = 1
        d = int(min(dist[c, t] for t in tops)) if tops else -1
        out.append(dict(game=gi, ply=int(g.ply), moved=moved[c] == "1", dist=d, y=y, q=float(qc), p=float(p[c]),
                        ce_q=_ce(y, qc), ce_p=_ce(y, ps),
                        brier_p=float((p[c] - y) ** 2 - p[c] * (1 - p[c]) / (mp - 1)), brier_q=float((qc - y) ** 2)))
    return out


def summarize(rows, label, n_boot=1000, seed=0):
    if not rows:
        return None
    games = sorted({r["game"] for r in rows})
    agg = {g: np.zeros(5) for g in games}  # n, ce_q, ce_p, brier_q, brier_p
    for r in rows:
        agg[r["game"]] += (1, r["ce_q"], r["ce_p"], r["brier_q"], r["brier_p"])
    a = np.array([agg[g] for g in games])
    def stats(x):
        n = x[:, 0].sum()
        return dict(ce_q=x[:, 1].sum() / n, ce_p=x[:, 2].sum() / n, ig=(x[:, 1].sum() - x[:, 2].sum()) / n,
                    bss=1 - x[:, 4].sum() / max(x[:, 3].sum(), 1e-12))
    point = stats(a)
    rng = np.random.default_rng(seed)
    boot = [stats(a[rng.integers(0, len(a), len(a))]) for _ in range(n_boot)]
    ci = {k: (float(np.percentile([b[k] for b in boot], 2.5)), float(np.percentile([b[k] for b in boot], 97.5)))
          for k in point}
    return dict(label=label, games=len(games), pieces=int(a[:, 0].sum()), **{k: float(v) for k, v in point.items()},
                ci95=ci)


def report(rows):
    out = [summarize(rows, "all")]
    for lo, hi in BUCKETS:
        out.append(summarize([r for r in rows if lo <= r["ply"] <= hi], f"ply {lo}-{hi}"))
    for mv in (False, True):
        out.append(summarize([r for r in rows if r["moved"] == mv], f"moved={mv}"))
    for lo, hi in ((0, 1), (2, 2), (3, 3), (4, 99)):
        out.append(summarize([r for r in rows if lo <= r["dist"] <= hi], f"dist {lo}-{hi} to marshal/general"))
    for s in filter(None, out):
        print(json.dumps(s), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model", nargs="?")
    ap.add_argument("games", type=int, nargs="?", default=0)
    ap.add_argument("seed0", type=int, nargs="?", default=0)
    ap.add_argument("--belief", default="D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-belief-v4-best.pt")
    ap.add_argument("--worlds", type=int, default=64)
    ap.add_argument("--per-game", type=float, default=6)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--out", default="")
    ap.add_argument("--report-only", nargs="*", help="summarize existing row files instead of playing")
    args = ap.parse_args()
    if args.report_only:
        report([json.loads(line) for f in args.report_only for line in open(f, encoding="utf-8")])
        return
    report(collect(args))


if __name__ == "__main__":
    main()

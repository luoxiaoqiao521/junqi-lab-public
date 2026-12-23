"""Does a small-piece probe pay for its price? Paired, forced comparison on the same position (diagnostic).

usage: probe_payoff.py <checkpoint> --out FILE.jsonl [--games 1000] [--seed 98000] [--per-game 8] [--device cuda]
       probe_payoff.py --summary FILE.jsonl
(PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build, TORCH_BLAS_PREFER_HIPBLASLT=0)

Positions: greedy self-play on human-train layouts, deals seed .. seed + games - 1 (98000-98999 are reserved for this).
Pair "probe":   the network's highest-ranked attack by a platoon, company or battalion commander on an enemy piece whose
                identity is open to the mover (more than one candidate), vs its highest-ranked quiet move.
Pair "control": the network's highest-ranked move that captures a flag (judge's truth, diagnostic only), vs its
                highest-ranked quiet move. Known to be good: if it is not clearly positive, the run decides nothing.
Both copies are played to the real end with the network at every seat. Score = first move minus quiet move for the
mover's team on the scale -1 (loss) .. 1 (win), so +0.03 is 1.5 points of win rate. SE is clustered by game (bootstrap).
Finished chunks of deals are kept in FILE; rerunning continues.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

POOL = "D:/junqi-lab/data/derived/layouts-dj/human-train.json"
SEEDS = (98000, 98999)
SPACING = 12         # own positions of one game are at least this many plies apart
MIN_GAIN, Z, Z_DROP = 0.03, 2.0, 1.645  # decision rule, fixed before any GPU data (2026-12-22)
CHUNK = 125          # deals per self-play batch
BIAS = ("The network plays both continuations. If it cannot use what a probe reveals, this measures the value of probing "
        "for this network, not for a better player.")
CONTROL_NOTE = ("The control finds capturable flags with the judge's hidden truth, so its size says nothing about normal play; "
                "it only shows that this test can detect a move known to be good.")


def options(game):
    """Legal canonical moves of the mover, sorted: (probes, flag captures, quiet moves)."""
    from junqi import CELLS, PASS_ACTION, judge
    view = game.observe(history_limit=1, canonical=True)
    can = np.asarray(game.legal_actions(canonical=True))
    can = can[can < PASS_ACTION]
    src, dst = can // CELLS, can % CELLS
    cells, support = np.asarray(view["cells"]), np.asarray(view["piece_support"]).astype(np.int64)
    kind, target = cells[src, 2], cells[dst, 1] >= 0  # column 2: own piece kinds; column 1: owner, -1 if empty
    unknown = (support[dst] & (support[dst] - 1)) != 0
    probes = can[target & (kind >= 1) & (kind <= 3) & unknown]
    flags = np.empty(0, can.dtype)
    if target.any():
        board = judge.snapshot(game)["board"]
        actions = np.asarray(game.legal_actions(canonical=False))
        mine = int(game.turn)
        flag_cells = {int(c) for c in np.flatnonzero((board[:, 1] == 11) & (board[:, 0] % 2 != mine % 2) & (board[:, 0] >= 0))}
        if any(int(a) < PASS_ACTION and int(a) % CELLS in flag_cells for a in actions):
            from junqi import transform_action
            flags = np.array([c for c in can[target] if int(transform_action(int(c), mine)) % CELLS in flag_cells], can.dtype)
    return probes, flags, can[~target]


def pick(plies, rng, count):
    """Random plies at least SPACING apart."""
    out = []
    for p in rng.permutation(plies):
        if all(abs(p - q) >= SPACING for q in out):
            out.append(int(p))
            if len(out) == count:
                break
    return out


def rank(policy, games):
    """For each game a dict canonical move -> probability under the network."""
    from junqi import judge
    from junqi.agent import pad_legal, select_rows
    b = judge.batch_from_games(games)
    obs = b.observe(history_limit=policy.history_length, canonical=True)
    ids, off = b.legal_actions(canonical=True)
    rows, rid, roff = select_rows(obs, ids, off, np.arange(len(games)))
    _, logits, _ = policy.predict(rows, rid, roff)
    pad = pad_legal(rid, roff)
    out = []
    for moves, x in zip(pad, np.asarray(logits, np.float64)):
        ok = moves >= 0
        p = np.exp(x[ok] - x[ok].max())
        out.append(dict(zip(moves[ok].tolist(), (p / p.sum()).tolist())))
    return out


def run_chunk(policy, seeds, per_game, batch):
    from junqi import judge
    from human_vs_model import playout
    from plan_search import selfplay
    pool = np.asarray(json.load(open(POOL, encoding="utf-8"))["layouts"], np.uint8)
    deals = [pool[np.random.default_rng(s).choice(len(pool), 4, replace=False)] for s in seeds]
    lines = selfplay(policy, deals, [s % 4 for s in seeds])
    jobs = []
    for s, deal, line in zip(seeds, deals, lines):
        def new():
            return judge.game_from_layouts(deal, first=s % 4, allow_pass=True, direction=1)
        g, found = new(), dict(probe={}, control={})
        for ply, a in enumerate(line):
            probes, flags, quiet = options(g)
            if len(quiet):
                if len(probes):
                    found["probe"][ply] = (probes, quiet)
                if len(flags):
                    found["control"][ply] = (flags, quiet)
            g.step(a, canonical=True)
        rng = np.random.default_rng([s, 7])
        want = [(p, k) for k, n in (("probe", per_game), ("control", 1)) for p in pick(list(found[k]), rng, n)]
        g, done = new(), 0
        for ply, kind in sorted(want):
            for a in line[done:ply]:
                g.step(a, canonical=True)
            done = ply
            jobs.append(dict(game=s, ply=ply, kind=kind, moves=found[kind][ply], state=judge.replay(**judge.record(g)), team=int(g.turn) % 2))
    rows = []
    for lo in range(0, len(jobs), batch):
        part = jobs[lo:lo + batch]
        probs = rank(policy, [j["state"] for j in part])
        value = []
        for arm in (0, 1):
            games = []
            for j, p in zip(part, probs):
                best = max(j["moves"][arm].tolist(), key=lambda m: p[int(m)])
                j[f"p{arm}"] = p[int(best)]
                g = judge.replay(**judge.record(j["state"]))
                before = judge.snapshot(g)["board"][:, 0] >= 0
                g.step(int(best), canonical=True)
                j[f"removed{arm}"] = int(before.sum() - (judge.snapshot(g)["board"][:, 0] >= 0).sum())
                games.append(g)
            # the limit is never meant to bind: playout would count an unfinished game as a draw
            value.append(playout(policy, games, 1, np.array([j["team"] for j in part]), limit=5000))
        for j, p, x, q in zip(part, probs, *value):
            rows.append(dict(game=j["game"], ply=j["ply"], kind=j["kind"], p_move=round(j["p0"], 5), p_quiet=round(j["p1"], 5),
                             top=round(max(p.values()), 5), score_move=float(x), score_quiet=float(q)))
    return rows


def estimate(rows):
    """Mean paired difference and its SE clustered by game."""
    if not rows:
        return None
    games = {g: i for i, g in enumerate(sorted({r["game"] for r in rows}))}
    s, n = np.zeros(len(games)), np.zeros(len(games))
    for r in rows:
        s[games[r["game"]]] += r["score_move"] - r["score_quiet"]
        n[games[r["game"]]] += 1
    boot = np.random.default_rng(0).integers(len(s), size=(2000, len(s)))
    d = np.array([r["score_move"] - r["score_quiet"] for r in rows])
    return dict(pairs=len(rows), games=len(s), diff=round(float(d.mean()), 4),
                se=round(float((s[boot].sum(1) / n[boot].sum(1)).std()), 4) if len(s) > 1 else None,
                move_better=int((d > 0).sum()), quiet_better=int((d < 0).sum()))


def verdict(control, main):
    """The rule fixed before the run (see module constants)."""
    if not control or not control["se"] or control["diff"] < Z * control["se"] or control["diff"] <= 0:
        return "NO DECISION: the flag-capture control is not clearly positive"
    if not main or not main["se"]:
        return "NO DECISION: too few pairs where the network prefers the quiet move"
    low, high = (main["diff"] + k * Z_DROP * main["se"] for k in (-1, 1))
    if main["diff"] >= MIN_GAIN and main["diff"] >= Z * main["se"]:
        return "CANDIDATE: probe, then branch on the outcome"
    if high < MIN_GAIN:
        return "DROP the probing line for this network"
    return f"UNRESOLVED: diff {main['diff']:+.4f}, 90% interval {low:+.4f} to {high:+.4f}; no claim either way"


def summary(rows, per_game):
    probe = [r for r in rows if r["kind"] == "probe"]
    quiet_first = [r for r in probe if r["p_quiet"] >= r["p_move"]]
    probe_first = [r for r in probe if r["p_quiet"] < r["p_move"]]
    out = dict(scale="-1 loss .. 1 win; divide by 2 for win-rate points", per_game=per_game, MIN_GAIN=MIN_GAIN, Z=Z,
               Z_DROP=Z_DROP, control_flag_capture=estimate([r for r in rows if r["kind"] == "control"]),
               network_prefers_quiet=estimate(quiet_first), network_prefers_probe=estimate(probe_first), all_probes=estimate(probe))
    out["by_phase"] = {f"ply {lo}-{hi - 1}": {n: estimate([r for r in part if lo <= r["ply"] < hi]) for n, part in
                                              (("prefers_quiet", quiet_first), ("prefers_probe", probe_first))}
                       for lo, hi in ((0, 60), (60, 130), (130, 10000))}
    out["by_probability_gap"] = {f"{lo:+.2f}..{hi:+.2f}": estimate([r for r in probe if lo <= r["p_move"] - r["p_quiet"] < hi])
                                 for lo, hi in ((-1, -.5), (-.5, -.2), (-.2, -.05), (-.05, 0), (0, .2), (.2, 1.01))}
    out["bias"] = BIAS
    out["control_note"] = CONTROL_NOTE
    out["rule"] = (f"on the prefers-quiet pairs, with a control at least {Z} SE above 0: CANDIDATE if diff >= {MIN_GAIN} and >= {Z} SE; "
                   f"DROP if diff + {Z_DROP} SE < {MIN_GAIN}; otherwise UNRESOLVED")
    out["verdict"] = verdict(out["control_flag_capture"], out["network_prefers_quiet"])
    return out


def selftest():
    c, bad = dict(diff=0.3, se=0.05), dict(diff=0.05, se=0.05)
    assert verdict(c, dict(diff=0.04, se=0.015)).startswith("CANDIDATE")
    assert verdict(c, dict(diff=0.04, se=0.03)).startswith("UNRESOLVED")   # too noisy to say
    assert verdict(c, dict(diff=0.02, se=0.015)).startswith("UNRESOLVED")
    assert verdict(c, dict(diff=-0.01, se=0.01)).startswith("DROP")
    assert verdict(c, dict(diff=0.02, se=0.005)).startswith("DROP")    # significant but too small
    assert verdict(bad, dict(diff=0.04, se=0.015)).startswith("NO DECISION")
    rng = np.random.default_rng(0)
    assert all(abs(a - b) >= SPACING for x in [pick(list(range(200)), rng, 4)] for i, a in enumerate(x) for b in x[:i])
    r = [dict(game=g, score_move=1.0, score_quiet=-1.0) for g in (1, 1, 2)]
    assert estimate(r)["diff"] == 2.0 and estimate(r)["games"] == 2 and estimate(r)["se"] == 0.0
    print("selftest ok")


def load(path):
    rows, done, per_game = [], set(), None
    if Path(path).exists():
        for line in open(path, encoding="utf-8"):
            x = json.loads(line)
            if "run" in x:
                per_game = x["run"]["per_game"]
            if "chunk" in x:
                done.add(x["chunk"])
                rows += x["rows"]
    return rows, done, per_game


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--summary")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--games", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=SEEDS[0])
    ap.add_argument("--per-game", type=int, default=8)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.summary:
        rows, _, per_game = load(a.summary)
        return print(json.dumps(summary(rows, per_game), indent=1))
    if not a.checkpoint or not a.out:
        ap.error("a checkpoint and --out are required")
    if not SEEDS[0] <= a.seed <= a.seed + a.games - 1 <= SEEDS[1]:
        ap.error(f"deals must stay inside the reserved range {SEEDS}")
    import hashlib
    from junqi.agent import CheckpointPolicy
    sha = hashlib.sha256(Path(a.checkpoint).read_bytes()).hexdigest()
    head = dict(checkpoint_sha256=sha, seed=a.seed, per_game=a.per_game, spacing=SPACING, pool=Path(POOL).name)
    if Path(a.out).exists():
        first = json.loads(open(a.out, encoding="utf-8").readline())
        if first.get("run") != head:
            sys.exit(f"{a.out} belongs to another run: {first.get('run')}")
    else:
        Path(a.out).write_text(json.dumps(dict(run=head, checkpoint=a.checkpoint)) + "\n", encoding="utf-8")
    policy = CheckpointPolicy(a.checkpoint, a.device, True, temperature=0.0, precision="bf16" if a.device == "cuda" else "fp32")
    rows, done, _ = load(a.out)
    t0 = time.time()
    for lo in range(a.seed, a.seed + a.games, CHUNK):
        seeds = list(range(lo, min(lo + CHUNK, a.seed + a.games)))
        key = f"{seeds[0]}-{seeds[-1]}"
        if key in done:
            continue
        new = run_chunk(policy, seeds, a.per_game, a.batch)
        with open(a.out, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(chunk=key, rows=new)) + "\n")
        rows += new
        print(key, "pairs so far", len(rows), round(time.time() - t0), "s", flush=True)
    print(json.dumps(dict(seconds=round(time.time() - t0), checkpoint=a.checkpoint, **summary(rows, a.per_game)), indent=1))


if __name__ == "__main__":
    main()
